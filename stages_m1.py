#!/usr/bin/env python3
"""
Stage 3 / M1 — structural JSON validator (Phase 4 of consistency guards).

This module is the deterministic gating validator that sits between
Stage 3a (LLM → JSON payload) and Stage 3b (LLM → markdown rendering)
in ``stages.stage_3_org_structure``. See ``docs/consistency_guards_proposal.md``
Phase 4 (rev. 4) for the architectural rationale — M1 is *primarily* a
gating check (a blocking finding stops 3b from rendering) and *secondarily*
a reporting bridge (its findings flow into the Sanity-check Report via
``run_consistency_review(precomputed_issues=...)``).

Two public callables:

* ``parse_and_validate_schema(payload)`` — pure schema-conformance check.
  Returns a ``SchemaValidationResult``; it does NOT raise on a bad LLM
  payload (that is a recoverable retry signal, not a setup error).
* ``validate_stage_3_entities(payload, *, rule_pack)`` — deterministic
  domain-rule checks (ENTITY duplicate, NUMERIC sum, METHODOLOGY double
  count). Returns an ``M1ValidationOutcome``.

Error taxonomy (T7 in proposal rev. 4):

1. Setup/config failure (e.g. rule pack is missing required severity for an
   M1 rule_id) → ``raise ValueError``. Mirrors how
   ``stages_review.lint_artifact_with_patterns`` handles broken regex.
2. LLM-output schema failure → ``SchemaValidationResult(ok=False, errors=…)``.
   Caller retries 3a with feedback.
3. Validation finding → ``M1ValidationFinding`` with ``blocking`` flag.
4. Parser uncertainty → non-blocking medium finding.

This module never imports from ``stages.py`` to keep import graph one-way.
``stages_review`` is imported only for ``ConsistencyIssue`` /
``ISSUE_SOURCE_M1_VALIDATOR`` (the reporting type); the file lives in a
dedicated module because Phase 5 will add a Stage 5 validator alongside.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from stages_review import (
    ALLOWED_SEVERITIES,
    ISSUE_SOURCE_M1_VALIDATOR,
    ConsistencyIssue,
)


# ── constants ────────────────────────────────────────────────────────────────

# Tolerance for NUMERIC_001 sum-of-shares check (per calibration).
# Real shareholder disclosures often round to 0.1pp; an exact 100.000 check
# would generate false positives on legitimate tables.
NUMERIC_SUM_TOLERANCE_PCT = 0.5

# Entity types accepted in the canonical entities[] registry.
ALLOWED_ENTITY_TYPES: tuple[str, ...] = (
    "person",
    "legal_entity",
    "trust",
    "state",
    "unknown",
)

# Circle categories.
ALLOWED_CIRCLE_CATEGORIES: tuple[str, ...] = ("named_leader", "unnamed_leader")

# Appointment actions.
ALLOWED_APPOINTMENT_ACTIONS: tuple[str, ...] = ("appointed", "departed")

# data_completeness values.
ALLOWED_DATA_COMPLETENESS: tuple[str, ...] = ("full", "partial", "sparse")

# Minimum length for evidence_quote — same invariant as Stage 8a quote
# validation (cleanroom anti-hallucination guard).
MIN_EVIDENCE_QUOTE_LENGTH = 10

# Tokens that count as "no real disclaimer" in metadata.notes when judging
# whether a NUMERIC sum mismatch is documented. Per Q3 calibration: an
# operator typing "-" or "n/a" must not silently downgrade a blocking
# finding to medium.
_EMPTY_NOTES_TOKENS = frozenset(
    {"-", "–", "—", "n/a", "na", "n.a.", "none", "tbd", "?", ""}
)


# ── data types ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SchemaValidationResult:
    """Output of pure schema-conformance check on a 3a JSON payload.

    Separate from ``M1ValidationOutcome`` because schema failure is a
    recoverable LLM-output condition (retry 3a), not a domain-rule
    finding to surface in the Sanity-check Report.
    """

    ok: bool
    errors: list[str] = field(default_factory=list)

    @property
    def feedback(self) -> str:
        """Human-readable summary suitable for embedding into the 3a retry
        prompt. Returns an empty string when ``ok`` is True.
        """

        if self.ok or not self.errors:
            return ""
        bullets = "\n".join(f"- {err}" for err in self.errors)
        return (
            "Your previous JSON response did not satisfy the required "
            "schema. Issues:\n" + bullets +
            "\nPlease return a single fenced JSON block that fully "
            "conforms to the schema described in the prompt."
        )


@dataclass(frozen=True)
class M1ValidationFinding:
    """One deterministic finding from the M1 validator.

    ``blocking`` controls control-flow: if any blocking finding is present
    the orchestrator must NOT proceed to 3b rendering — it retries 3a or
    fails the stage without artifact.
    """

    rule_id: str
    severity: str
    quote: str
    issue: str
    suggested_fix: str
    blocking: bool


@dataclass
class M1ValidationOutcome:
    """Aggregate result of running the M1 validator on a 3a JSON payload."""

    findings: list[M1ValidationFinding] = field(default_factory=list)

    @property
    def blocking_findings(self) -> list[M1ValidationFinding]:
        return [f for f in self.findings if f.blocking]

    @property
    def reportable_findings(self) -> list[M1ValidationFinding]:
        """All findings (blocking + non-blocking) that should appear in the
        Sanity-check Report when the artifact eventually renders. If the
        run ends in `failed without artifact` (blocking findings survive
        retry exhaust), no report is produced — see T12 in proposal rev. 4.
        """

        return list(self.findings)


# ── feedback rendering for the 3a retry prompt ───────────────────────────────


def render_blocking_feedback(outcome: M1ValidationOutcome) -> str:
    """Build a human-readable description of blocking findings to embed in
    the 3a retry prompt. Returns empty string when there is nothing to
    surface (no blocking findings).
    """

    blocking = outcome.blocking_findings
    if not blocking:
        return ""
    bullets = "\n".join(
        f"- [{f.rule_id}] {f.issue}" + (
            f" — suggested fix: {f.suggested_fix}" if f.suggested_fix else ""
        )
        for f in blocking
    )
    return (
        "Your previous JSON response violated deterministic Stage 3 "
        "consistency rules. Findings:\n" + bullets +
        "\nPlease return a corrected JSON payload."
    )


# ── helper conversions ───────────────────────────────────────────────────────


def m1_findings_to_dicts(
    outcome: M1ValidationOutcome,
) -> list[dict]:
    """Serialize ``M1ValidationOutcome.findings`` to JSON-ready dicts.

    Used by Stage 3 retry-exhaust persistence (Phase 4.1.5 / T24) to write
    a ``findings.json`` sidecar next to the failing payload.
    """

    return [asdict(f) for f in outcome.findings]


def m1_findings_to_issues(
    outcome: M1ValidationOutcome,
) -> list[ConsistencyIssue]:
    """Convert M1 findings into ConsistencyIssue records suitable for
    ``run_consistency_review(precomputed_issues=...)``.

    The conversion drops the ``blocking`` flag — control-flow lives
    upstream in the orchestrator; the report only cares about the
    rule_id, severity, quote, narrative, and fix.
    """

    issues: list[ConsistencyIssue] = []
    for finding in outcome.reportable_findings:
        family = finding.rule_id.split("_", 1)[0]
        issues.append(
            ConsistencyIssue(
                rule_id=finding.rule_id,
                rule_family=family,
                severity=finding.severity,
                quote=finding.quote,
                issue=finding.issue,
                suggested_fix=finding.suggested_fix,
                source=ISSUE_SOURCE_M1_VALIDATOR,
            )
        )
    return issues


# ── schema validation (pure structural check) ────────────────────────────────


def _is_str(value: Any) -> bool:
    return isinstance(value, str)


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_optional_str(value: Any) -> bool:
    return value is None or isinstance(value, str)


def _is_number_or_none(value: Any) -> bool:
    return value is None or isinstance(value, (int, float))


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _check_object_keys(
    obj: Any, *, required: Iterable[str], context: str, errors: list[str]
) -> bool:
    if not isinstance(obj, dict):
        errors.append(f"{context}: expected object, got {type(obj).__name__}")
        return False
    missing = [k for k in required if k not in obj]
    if missing:
        errors.append(f"{context}: missing required key(s): {sorted(missing)}")
        return False
    return True


def _validate_entity(entity: Any, *, idx: int, errors: list[str]) -> str | None:
    """Return entity_id on success, None on failure."""

    ctx = f"entities[{idx}]"
    if not _check_object_keys(
        entity,
        required=("entity_id", "legal_name", "aliases", "entity_type"),
        context=ctx,
        errors=errors,
    ):
        return None
    eid = entity.get("entity_id")
    if not _is_nonempty_str(eid):
        errors.append(f"{ctx}.entity_id: must be a non-empty string")
        return None
    if not _is_nonempty_str(entity.get("legal_name")):
        errors.append(f"{ctx}.legal_name: must be a non-empty string")
    aliases = entity.get("aliases")
    if not isinstance(aliases, list) or not all(_is_str(a) for a in aliases):
        errors.append(f"{ctx}.aliases: must be a list of strings (may be empty)")
    et = entity.get("entity_type")
    if et not in ALLOWED_ENTITY_TYPES:
        errors.append(
            f"{ctx}.entity_type: must be one of {sorted(ALLOWED_ENTITY_TYPES)}, got {et!r}"
        )
    return eid if _is_nonempty_str(eid) else None


def _validate_evidence_row(
    row: Any,
    *,
    context: str,
    required_extra: Iterable[str],
    errors: list[str],
    known_entity_ids: set[str],
) -> None:
    base_required = ("entity_id_ref", "evidence_quote", "source_file")
    required = tuple(base_required) + tuple(required_extra)
    if not _check_object_keys(
        row, required=required, context=context, errors=errors
    ):
        return
    ref = row.get("entity_id_ref")
    if not _is_nonempty_str(ref):
        errors.append(f"{context}.entity_id_ref: must be a non-empty string")
    elif ref not in known_entity_ids:
        errors.append(
            f"{context}.entity_id_ref: {ref!r} not found in entities[] registry"
        )
    quote = row.get("evidence_quote")
    if not _is_str(quote) or len(quote.strip()) < MIN_EVIDENCE_QUOTE_LENGTH:
        errors.append(
            f"{context}.evidence_quote: must be a string of >= "
            f"{MIN_EVIDENCE_QUOTE_LENGTH} characters"
        )
    if not _is_nonempty_str(row.get("source_file")):
        errors.append(f"{context}.source_file: must be a non-empty string")


def parse_and_validate_schema(
    payload: Any,
    *,
    logger: logging.Logger | None = None,
) -> SchemaValidationResult:
    """Validate a 3a JSON payload against the Stage 3 schema.

    Returns a ``SchemaValidationResult``. Schema failure is NOT raised —
    the caller (orchestrator) interprets ``ok=False`` as a recoverable
    retry signal. Only setup errors (which this function does not have)
    would raise.
    """

    errors: list[str] = []

    if not _check_object_keys(
        payload,
        required=(
            "entities",
            "shareholders",
            "executives",
            "circles",
            "appointments",
            "external_speakers",
            "metadata",
        ),
        context="payload",
        errors=errors,
    ):
        return SchemaValidationResult(ok=False, errors=errors)

    # entities[] — canonical registry.
    entities = payload.get("entities")
    if not isinstance(entities, list):
        errors.append("payload.entities: must be a list")
        return SchemaValidationResult(ok=False, errors=errors)
    known_entity_ids: set[str] = set()
    for idx, ent in enumerate(entities):
        eid = _validate_entity(ent, idx=idx, errors=errors)
        if eid is not None:
            if eid in known_entity_ids:
                errors.append(
                    f"entities[{idx}].entity_id: duplicate id {eid!r} — "
                    f"must be globally unique within entities[]"
                )
            known_entity_ids.add(eid)

    # shareholders[]
    shareholders = payload.get("shareholders")
    if not isinstance(shareholders, list):
        errors.append("payload.shareholders: must be a list")
    else:
        for idx, row in enumerate(shareholders):
            ctx = f"shareholders[{idx}]"
            _validate_evidence_row(
                row,
                context=ctx,
                required_extra=("share_pct", "is_partial"),
                errors=errors,
                known_entity_ids=known_entity_ids,
            )
            if isinstance(row, dict):
                if not _is_number_or_none(row.get("share_pct")):
                    errors.append(
                        f"{ctx}.share_pct: must be a number or null"
                    )
                if not _is_bool(row.get("is_partial")):
                    errors.append(f"{ctx}.is_partial: must be a boolean")

    # executives[] + external_speakers[] — same shape
    for list_key in ("executives", "external_speakers"):
        rows = payload.get(list_key)
        if not isinstance(rows, list):
            errors.append(f"payload.{list_key}: must be a list")
            continue
        for idx, row in enumerate(rows):
            ctx = f"{list_key}[{idx}]"
            _validate_evidence_row(
                row,
                context=ctx,
                required_extra=("role",),
                errors=errors,
                known_entity_ids=known_entity_ids,
            )
            if isinstance(row, dict) and not _is_nonempty_str(row.get("role")):
                errors.append(f"{ctx}.role: must be a non-empty string")

    # circles[]
    circles = payload.get("circles")
    if not isinstance(circles, list):
        errors.append("payload.circles: must be a list")
    else:
        circle_ids: set[str] = set()
        for idx, circle in enumerate(circles):
            ctx = f"circles[{idx}]"
            if not _check_object_keys(
                circle,
                required=(
                    "circle_id",
                    "unit_name",
                    "category",
                    "named_leaders",
                    "unnamed_members",
                    "evidence_quote",
                    "source_file",
                ),
                context=ctx,
                errors=errors,
            ):
                continue
            cid = circle.get("circle_id")
            if not _is_nonempty_str(cid):
                errors.append(f"{ctx}.circle_id: must be a non-empty string")
            elif cid in circle_ids:
                errors.append(f"{ctx}.circle_id: duplicate id {cid!r}")
            else:
                circle_ids.add(cid)
            if not _is_nonempty_str(circle.get("unit_name")):
                errors.append(
                    f"{ctx}.unit_name: must be a non-empty string (the "
                    f"semantic identifier of the org unit — used by the M1 "
                    f"validator to detect double-counting across categories)"
                )
            cat = circle.get("category")
            if cat not in ALLOWED_CIRCLE_CATEGORIES:
                errors.append(
                    f"{ctx}.category: must be one of {sorted(ALLOWED_CIRCLE_CATEGORIES)}"
                )
            for sub_key in ("named_leaders", "unnamed_members"):
                values = circle.get(sub_key)
                if not isinstance(values, list) or not all(
                    _is_str(v) for v in values
                ):
                    errors.append(
                        f"{ctx}.{sub_key}: must be a list of strings (may be empty)"
                    )
                    continue
                if sub_key == "named_leaders":
                    for v in values:
                        if v not in known_entity_ids:
                            errors.append(
                                f"{ctx}.named_leaders: entity_id_ref "
                                f"{v!r} not found in entities[] registry"
                            )
            quote = circle.get("evidence_quote")
            if not _is_str(quote) or len(quote.strip()) < MIN_EVIDENCE_QUOTE_LENGTH:
                errors.append(
                    f"{ctx}.evidence_quote: must be a string of >= "
                    f"{MIN_EVIDENCE_QUOTE_LENGTH} characters"
                )
            if not _is_nonempty_str(circle.get("source_file")):
                errors.append(f"{ctx}.source_file: must be a non-empty string")

    # appointments[]
    appointments = payload.get("appointments")
    if not isinstance(appointments, list):
        errors.append("payload.appointments: must be a list")
    else:
        for idx, row in enumerate(appointments):
            ctx = f"appointments[{idx}]"
            _validate_evidence_row(
                row,
                context=ctx,
                required_extra=("role", "action", "date"),
                errors=errors,
                known_entity_ids=known_entity_ids,
            )
            if isinstance(row, dict):
                if not _is_nonempty_str(row.get("role")):
                    errors.append(f"{ctx}.role: must be a non-empty string")
                if row.get("action") not in ALLOWED_APPOINTMENT_ACTIONS:
                    errors.append(
                        f"{ctx}.action: must be one of "
                        f"{sorted(ALLOWED_APPOINTMENT_ACTIONS)}"
                    )
                if not _is_optional_str(row.get("date")):
                    errors.append(f"{ctx}.date: must be a string or null")

    # metadata
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        errors.append("payload.metadata: must be an object")
    else:
        if not _is_optional_str(metadata.get("as_of_date")):
            errors.append("metadata.as_of_date: must be a string or null")
        dc = metadata.get("data_completeness")
        if dc not in ALLOWED_DATA_COMPLETENESS:
            errors.append(
                f"metadata.data_completeness: must be one of "
                f"{sorted(ALLOWED_DATA_COMPLETENESS)}, got {dc!r}"
            )
        if not _is_str(metadata.get("notes", "")):
            errors.append("metadata.notes: must be a string (empty string OK)")

    if errors and logger:
        logger.debug("M1 schema validation: %d issue(s)", len(errors))
    return SchemaValidationResult(ok=not errors, errors=errors)


# ── domain-rule validators ───────────────────────────────────────────────────


def _rule_severity(rule_pack: dict, rule_id: str) -> str:
    """Look up canonical severity for ``rule_id`` from the rule pack.

    Raises ``ValueError`` if the rule is missing or has an invalid
    severity — this is a setup error (T7 case #1), not a data error.
    Mirrors ``stages_review._coerce_issues`` invariant: severity is
    canonical from the rule pack, never from the actuator.
    """

    for rule in rule_pack.get("rules", []):
        if not isinstance(rule, dict):
            continue
        if rule.get("id") == rule_id:
            sev = rule.get("severity")
            if isinstance(sev, str) and sev in ALLOWED_SEVERITIES:
                return sev
            raise ValueError(
                f"M1 setup: rule {rule_id!r} has invalid severity {sev!r} in rule pack"
            )
    raise ValueError(
        f"M1 setup: rule {rule_id!r} not found in stage_3 rule pack"
    )


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().lower()


def _notes_are_meaningful(notes: str) -> bool:
    """True when metadata.notes contains a real disclaimer, not a placeholder.

    Per Q3 calibration: '-', 'n/a', empty etc. must NOT count as a
    documented disclaimer — that would silently downgrade a blocking
    NUMERIC finding.
    """

    stripped = notes.strip().lower()
    if not stripped:
        return False
    if stripped in _EMPTY_NOTES_TOKENS:
        return False
    # Notes consisting solely of punctuation / whitespace / dashes are
    # treated as empty.
    if re.fullmatch(r"[\s\-–—.,;:?!]+", stripped):
        return False
    # Require at least a handful of alphabetical characters — heuristic
    # for "the operator actually wrote a sentence".
    letters = sum(1 for ch in stripped if ch.isalpha())
    return letters >= 5


def _check_entity_duplicates(
    payload: dict, *, rule_pack: dict
) -> list[M1ValidationFinding]:
    """ENTITY_001 — duplicate entities via legal_name or alias-set intersection.

    Both cases are blocking high (per stage_3.yaml). The validator emits
    one finding per offending pair; pairs are reported using the *first*
    occurrence's evidence-quote-equivalent string. Since the entities[]
    registry has no row-level evidence_quote, ``quote`` falls back to a
    JSON-space synthetic identifier — Stage 8a's quote-validation will
    not match this verbatim in the rendered markdown, which is fine:
    M1 is allowed JSON-space-only quotes per T7.
    """

    findings: list[M1ValidationFinding] = []
    entities = payload.get("entities", [])
    if not isinstance(entities, list):
        return findings

    severity = _rule_severity(rule_pack, "ENTITY_001")

    # Build alias-set keyed by index for pairwise comparison.
    normalized: list[tuple[int, dict, str, set[str]]] = []
    for idx, ent in enumerate(entities):
        if not isinstance(ent, dict):
            continue
        legal = _normalize_name(str(ent.get("legal_name", "")))
        aliases = ent.get("aliases", []) or []
        alias_set: set[str] = set()
        if legal:
            alias_set.add(legal)
        for a in aliases:
            if isinstance(a, str):
                norm = _normalize_name(a)
                if norm:
                    alias_set.add(norm)
        normalized.append((idx, ent, legal, alias_set))

    reported_pairs: set[tuple[str, str]] = set()
    for i, (_idx_a, ent_a, legal_a, set_a) in enumerate(normalized):
        for _idx_b, ent_b, legal_b, set_b in normalized[i + 1 :]:
            id_a = str(ent_a.get("entity_id", ""))
            id_b = str(ent_b.get("entity_id", ""))
            if not id_a or not id_b or id_a == id_b:
                continue
            pair_key = tuple(sorted((id_a, id_b)))
            if pair_key in reported_pairs:
                continue
            overlap = set_a & set_b
            if overlap:
                reported_pairs.add(pair_key)
                shared = sorted(overlap)
                findings.append(
                    M1ValidationFinding(
                        rule_id="ENTITY_001",
                        severity=severity,
                        # JSON-space identifier — Stage 8a substring guard
                        # is bypassed because M1 findings come in via
                        # precomputed_issues, not the LLM payload.
                        quote=(
                            f"entities[{id_a}] and entities[{id_b}] "
                            f"share alias/name: {', '.join(shared)}"
                        ),
                        issue=(
                            f"Entities {id_a!r} and {id_b!r} share normalized "
                            f"name/alias(es) {sorted(overlap)}. Two registry "
                            f"rows with overlapping identity are forbidden — "
                            f"either merge them or list each alias only "
                            f"under one entity_id."
                        ),
                        suggested_fix=(
                            f"Pick one canonical entity_id "
                            f"({id_a!r} or {id_b!r}) and move the shared "
                            f"alias(es) under it; drop the duplicate row."
                        ),
                        blocking=True,
                    )
                )
    return findings


def _check_numeric_sum(
    payload: dict, *, rule_pack: dict
) -> list[M1ValidationFinding]:
    """NUMERIC_001 — sum of shareholders[].share_pct sanity check.

    Blocking high ONLY when:
      * sum is outside [100 - tolerance, 100 + tolerance], AND
      * metadata.data_completeness == "full", AND
      * no shareholder row has is_partial == True, AND
      * metadata.notes is not meaningful (per ``_notes_are_meaningful``).

    Otherwise non-blocking medium (sum mismatch with documented
    disclaimer). Sum entirely null/empty → no finding (treat as not
    disclosed; markdown layer is responsible for surfacing the gap).
    """

    findings: list[M1ValidationFinding] = []
    shareholders = payload.get("shareholders", [])
    if not isinstance(shareholders, list) or not shareholders:
        return findings
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}

    severity_high = _rule_severity(rule_pack, "NUMERIC_001")
    # Non-blocking branch downgrades to medium — same rule_id, different
    # severity because the disclaimer mitigates the risk per the
    # severity-policy semantics in the proposal.
    severity_low_branch = "medium" if severity_high == "high" else severity_high

    numeric_rows: list[tuple[int, float, bool]] = []
    for idx, row in enumerate(shareholders):
        if not isinstance(row, dict):
            continue
        pct = row.get("share_pct")
        is_partial = bool(row.get("is_partial", False))
        if isinstance(pct, (int, float)):
            numeric_rows.append((idx, float(pct), is_partial))

    if not numeric_rows:
        return findings  # nothing to sum

    total = sum(pct for _, pct, _ in numeric_rows)
    if abs(total - 100.0) <= NUMERIC_SUM_TOLERANCE_PCT:
        return findings

    any_partial_row = any(is_partial for _, _, is_partial in numeric_rows)
    data_completeness = metadata.get("data_completeness", "full")
    notes = str(metadata.get("notes", ""))
    has_disclaimer = (
        data_completeness != "full"
        or any_partial_row
        or _notes_are_meaningful(notes)
    )

    if has_disclaimer:
        severity = severity_low_branch
        blocking = False
        narrative = (
            f"Sum of shareholders[].share_pct = {total:.2f}% deviates from "
            f"100% by more than ±{NUMERIC_SUM_TOLERANCE_PCT}%. A disclaimer "
            f"is present (data_completeness={data_completeness!r}, "
            f"is_partial rows={'yes' if any_partial_row else 'no'}, "
            f"notes={'set' if notes.strip() else 'empty'}); finding is "
            f"surfaced as non-blocking for the operator to verify."
        )
        fix = (
            "Confirm the disclaimer in metadata.notes is accurate (different "
            "snapshot dates, direct vs indirect ownership, option program "
            "dilution, etc.) — or correct the share_pct values."
        )
    else:
        severity = severity_high
        blocking = True
        narrative = (
            f"Sum of shareholders[].share_pct = {total:.2f}% — deviates from "
            f"100% by more than ±{NUMERIC_SUM_TOLERANCE_PCT}% with no "
            f"disclaimer (data_completeness=='full', no is_partial rows, "
            f"metadata.notes empty/placeholder)."
        )
        fix = (
            "Either correct the share_pct values to sum to 100%, mark "
            "incomplete rows with is_partial=true, set "
            "data_completeness='partial', or document the cause of the "
            "mismatch in metadata.notes."
        )

    findings.append(
        M1ValidationFinding(
            rule_id="NUMERIC_001",
            severity=severity,
            quote=f"shareholders[].share_pct sum = {total:.2f}% (expected 100% ±{NUMERIC_SUM_TOLERANCE_PCT})",
            issue=narrative,
            suggested_fix=fix,
            blocking=blocking,
        )
    )
    return findings


def _check_methodology_double_count(
    payload: dict, *, rule_pack: dict
) -> list[M1ValidationFinding]:
    """METHODOLOGY_001 — same org unit (circle) recorded under BOTH
    `category="named_leader"` AND `category="unnamed_leader"` across the
    `circles[]` array.

    Mirrors the markdown-level defect "RKO appears in both '4.1 круги с
    лидером' and '4.2 круги без лидера' sections". The canonical unit
    identifier for this check is the normalised ``unit_name`` field (a
    required Phase 4 schema field): two circles with the same normalised
    unit_name but different categories double-count the unit.

    A complementary cross-row entity overlap is also flagged: if the same
    ``entity_id`` is listed as a named leader of one circle and as an
    unnamed member of another, that is also a methodology defect.
    """

    findings: list[M1ValidationFinding] = []
    circles = payload.get("circles", [])
    if not isinstance(circles, list):
        return findings

    severity = _rule_severity(rule_pack, "METHODOLOGY_001")

    # Bucket circles by normalised unit_name → set of (category, circle_id).
    by_unit: dict[str, list[tuple[str, str]]] = {}
    for circle in circles:
        if not isinstance(circle, dict):
            continue
        unit_name = str(circle.get("unit_name", "")).strip()
        if not unit_name:
            continue
        norm = _normalize_name(unit_name)
        category = str(circle.get("category", "")).strip()
        cid = str(circle.get("circle_id", "")).strip()
        by_unit.setdefault(norm, []).append((category, cid))

    reported_units: set[str] = set()
    for norm_unit, rows in by_unit.items():
        categories = {cat for cat, _ in rows}
        if {"named_leader", "unnamed_leader"} <= categories:
            if norm_unit in reported_units:
                continue
            reported_units.add(norm_unit)
            named_cids = [cid for cat, cid in rows if cat == "named_leader"]
            unnamed_cids = [cid for cat, cid in rows if cat == "unnamed_leader"]
            findings.append(
                M1ValidationFinding(
                    rule_id="METHODOLOGY_001",
                    severity=severity,
                    quote=(
                        f"unit {norm_unit!r} appears as named_leader in "
                        f"circle_ids {sorted(named_cids)} and as "
                        f"unnamed_leader in circle_ids {sorted(unnamed_cids)}"
                    ),
                    issue=(
                        f"Org unit {norm_unit!r} is recorded under both "
                        f"`category=\"named_leader\"` and "
                        f"`category=\"unnamed_leader\"`. A single unit must "
                        f"appear in exactly one classification — either the "
                        f"leader is publicly attributed or it is not."
                    ),
                    suggested_fix=(
                        "Pick the appropriate category for this unit and "
                        "remove the duplicate circle row. If the leader was "
                        "appointed mid-period, keep only the named_leader "
                        "row and document the transition in metadata.notes."
                    ),
                    blocking=True,
                )
            )

    # Complementary check: same entity_id in named_leaders of one circle
    # AND in unnamed_members of another. Catches the "leader is named in
    # circle A but circle B lists them as an unnamed contributor" defect.
    named: dict[str, list[str]] = {}    # entity_id -> [circle_id, ...]
    unnamed: dict[str, list[str]] = {}  # entity_id-or-token -> [circle_id, ...]

    for circle in circles:
        if not isinstance(circle, dict):
            continue
        cid = str(circle.get("circle_id", ""))
        for leader in circle.get("named_leaders", []) or []:
            if isinstance(leader, str) and leader.strip():
                named.setdefault(leader.strip(), []).append(cid)
        for member in circle.get("unnamed_members", []) or []:
            if isinstance(member, str) and member.strip():
                unnamed.setdefault(member.strip(), []).append(cid)

    seen_pairs: set[tuple[str, str, str]] = set()
    for leader_id, named_circles in named.items():
        if leader_id in unnamed:
            pair_key = (
                leader_id,
                ",".join(sorted(named_circles)),
                ",".join(sorted(unnamed[leader_id])),
            )
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            findings.append(
                M1ValidationFinding(
                    rule_id="METHODOLOGY_001",
                    severity=severity,
                    quote=(
                        f"entity {leader_id!r} appears as named_leader in "
                        f"circles {named_circles} and as unnamed_member in "
                        f"circles {unnamed[leader_id]}"
                    ),
                    issue=(
                        f"Entity {leader_id!r} is recorded both as a named "
                        f"leader (circles {named_circles}) and as an "
                        f"unnamed member (circles {unnamed[leader_id]}). "
                        f"A person/role must appear in only one classification."
                    ),
                    suggested_fix=(
                        "Pick the appropriate category for this entity and "
                        "remove the duplicate listing. If the leader was "
                        "appointed mid-period, keep only the named_leader "
                        "row and add a temporal note."
                    ),
                    blocking=True,
                )
            )

    return findings


# ── orchestrator entry point ────────────────────────────────────────────────


def validate_stage_3_entities(
    payload: dict,
    *,
    rule_pack: dict,
    logger: logging.Logger | None = None,
) -> M1ValidationOutcome:
    """Run all M1 domain-rule checks on a 3a JSON payload.

    Assumes ``payload`` has already passed ``parse_and_validate_schema``
    — i.e. is structurally well-formed. Domain rules can still flag
    findings (duplicate entities, sum mismatches, double-counting).

    ``rule_pack`` must contain entries for ENTITY_001, NUMERIC_001,
    METHODOLOGY_001 with valid severities. Otherwise a setup
    ``ValueError`` is raised (T7 case #1).
    """

    if not isinstance(payload, dict):
        raise ValueError(
            "M1 validator: payload must be a dict (post-schema). "
            "Call parse_and_validate_schema first."
        )
    if not isinstance(rule_pack, dict):
        raise ValueError("M1 validator: rule_pack must be a dict")

    findings: list[M1ValidationFinding] = []
    findings.extend(_check_entity_duplicates(payload, rule_pack=rule_pack))
    findings.extend(_check_numeric_sum(payload, rule_pack=rule_pack))
    findings.extend(_check_methodology_double_count(payload, rule_pack=rule_pack))

    if logger:
        blocking_count = sum(1 for f in findings if f.blocking)
        logger.info(
            "M1 validator (stage_3): %d finding(s), %d blocking",
            len(findings),
            blocking_count,
        )

    return M1ValidationOutcome(findings=findings)
