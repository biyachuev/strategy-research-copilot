#!/usr/bin/env python3
"""
Stage 8a — Internal Consistency Review (cleanroom).

Phase 2 of the consistency-guards plan from
``docs/consistency_guards_proposal.md``.

This module is intentionally separate from ``stages.py``: Stage 8a is a
reusable review function (callable for Stage 3 / 5 / 6), not a one-off stage.
Keeping it isolated avoids tangling review logic with generation logic and
keeps the cache / banner / report helpers in one place.

Public entry points used by the orchestrator:

* ``run_consistency_review(stage_id, artifact_path, args, logger,
  prompts_dir, rule_packs_dir)`` — full pipeline: load rule pack, call
  reviewer, save report, insert/strip banner, return ``ReviewOutcome``.
* ``review_artifact(...)`` — lower level: returns parsed issues + cache info.
* ``apply_warning_banner`` / ``strip_warning_banner`` — banner I/O.
* ``compute_review_cache_key`` — exposed for tests.

Cleanroom contract: the reviewer receives only the final artifact, the rule
pack, and the M6 glossary. Sources are not provided.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from argparse import Namespace
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import yaml  # hard dep since Phase 2; declared in requirements.txt + pyproject.toml

import core_support
from core_support import call_claude, extract_json_from_response, load_prompt

# ── constants ────────────────────────────────────────────────────────────────

REVIEW_MODE_INTERNAL = "internal"
ALLOWED_REVIEW_MODES = (REVIEW_MODE_INTERNAL,)

# Severity policy version — bump when policy semantics change so that the
# Stage 8a cache invalidates automatically. The version is part of the cache
# key and is independent of the rule-pack version.
SEVERITY_POLICY_VERSION = 1

ALLOWED_SEVERITIES: tuple[str, ...] = ("high", "medium", "low")
SEVERITY_ORDER: dict[str, int] = {"high": 0, "medium": 1, "low": 2}

# Idempotent banner markers — strip + reinsert on every review run so banners
# never compound across re-runs of Stage 8a (e.g. via ``--from-stage``).
BANNER_START = "<!-- consistency_banner_start -->"
BANNER_END = "<!-- consistency_banner_end -->"
_BANNER_BLOCK_RE = re.compile(
    r"<!--\s*consistency_banner_start\s*-->[\s\S]*?<!--\s*consistency_banner_end\s*-->\n*",
    re.IGNORECASE,
)

# Stage_id → rule-pack filename (rule_packs/<stage_id>.yaml).
_STAGE_TO_RULE_PACK: dict[str, str] = {
    "stage_3": "stage_3.yaml",
    "stage_5": "stage_5.yaml",
    "stage_6": "stage_6.yaml",
}

# Family prefixes inferred from rule_id. Mirrors the schema declared in
# rule_packs/_meta.yaml; updated in lockstep when a new family is added.
_RULE_FAMILIES: tuple[str, ...] = (
    "AUTHORITY",
    "ENTITY",
    "NUMERIC",
    "UNKNOWN_SPECIFICITY",
    "METHODOLOGY",
    "CITATION",
)


# ── data types ───────────────────────────────────────────────────────────────


# Phase 3 (M5-light) + Phase 4 (M1 validator) actuator sources.
ISSUE_SOURCE_REGEX = "regex"
ISSUE_SOURCE_LLM = "llm"
ISSUE_SOURCE_M1_VALIDATOR = "m1_validator"
ALLOWED_ISSUE_SOURCES: tuple[str, ...] = (
    ISSUE_SOURCE_REGEX,
    ISSUE_SOURCE_LLM,
    ISSUE_SOURCE_M1_VALIDATOR,
)


# Phase 5 (T25): post-patch status emitted by Stage 8b. ``None`` for
# read-only paths (Stage 8a alone, or stages where Stage 8b was skipped
# entirely). Stage 8b sets it on every issue it inspects, even when the
# verdict is "no route" — see ``stages_patch.run_consistency_patcher``.
POST_PATCH_STATUS_RESOLVED = "resolved"
POST_PATCH_STATUS_MARKDOWN_ANNOTATED = "markdown_annotated"
POST_PATCH_STATUS_PATCH_REJECTED = "patch_rejected"
POST_PATCH_STATUS_SKIPPED = "skipped"
ALLOWED_POST_PATCH_STATUSES: tuple[str, ...] = (
    POST_PATCH_STATUS_RESOLVED,
    POST_PATCH_STATUS_MARKDOWN_ANNOTATED,
    POST_PATCH_STATUS_PATCH_REJECTED,
    POST_PATCH_STATUS_SKIPPED,
)


@dataclass(frozen=True)
class ConsistencyIssue:
    rule_id: str
    rule_family: str
    severity: str
    quote: str
    issue: str
    suggested_fix: str
    # Phase 3: which actuator surfaced this issue. Default keeps Phase 2
    # call sites and cached payloads (which never had the field) on the
    # LLM branch — only the new lint path sets it explicitly.
    source: str = ISSUE_SOURCE_LLM
    # Phase 5 / T25: post-patch verdict emitted by Stage 8b. ``None`` means
    # Stage 8b did not touch this issue (default for cached Stage 8a-only
    # payloads pre-Phase-5). The label may optionally carry a reason
    # suffixed by ``": <reason>"`` for ``patch_rejected`` (the reason text
    # surfaces in the rendered Sanity-check Report).
    post_patch_status: str | None = None


@dataclass
class ReviewResult:
    """Outcome of a single ``review_artifact()`` call.

    ``error`` is set ONLY when Claude failed to produce a usable JSON
    response. In that case ``issues`` is empty and the caller decides
    whether to hard-fail the stage (Phase 2 default per user choice).
    """

    issues: list[ConsistencyIssue]
    counts: dict[str, int]
    cache_key: str
    cache_hit: bool
    error: str | None = None
    raw_response: str | None = None


@dataclass
class ReviewOutcome:
    """High-level result returned to the orchestrator."""

    status: str  # "completed" | "completed_with_warnings" | "failed"
    result: ReviewResult | None
    report_path: Path | None
    has_high: bool = False
    skipped: bool = False
    skip_reason: str | None = None


# ── rule-pack loading ────────────────────────────────────────────────────────


def _rule_family(rule_id: str) -> str | None:
    for family in _RULE_FAMILIES:
        if rule_id.startswith(family + "_"):
            return family
    return None


def _is_rule_active(rule: dict) -> bool:
    """A rule is active if it has at least one non-empty actuator
    (forbidden_pattern OR llm_check_prompt). Phase 1 schema lets both be
    null/empty for declared-but-not-yet-wired rules; Phase 2 filters them out
    so the LLM doesn't waste attention on placeholders.
    """

    pattern = rule.get("forbidden_pattern")
    prompt = rule.get("llm_check_prompt")
    return bool((pattern and str(pattern).strip()) or (prompt and str(prompt).strip()))


def load_rule_pack(stage_id: str, rule_packs_dir: Path) -> tuple[dict, str]:
    """Load a stage rule pack from YAML.

    Returns ``(parsed_dict, raw_yaml_text)``. The raw YAML text is part of the
    cache key so that any whitespace/comment change invalidates the cache,
    matching the proposal's spec.
    """

    if stage_id not in _STAGE_TO_RULE_PACK:
        raise ValueError(f"Unknown stage_id for rule pack: {stage_id!r}")
    pack_path = rule_packs_dir / _STAGE_TO_RULE_PACK[stage_id]
    if not pack_path.exists():
        raise FileNotFoundError(f"Rule pack not found: {pack_path}")
    raw_text = pack_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError(f"Rule pack {pack_path.name} is not a YAML mapping")
    if parsed.get("stage") != stage_id:
        raise ValueError(
            f"Rule pack {pack_path.name}: stage field {parsed.get('stage')!r} "
            f"does not match {stage_id!r}"
        )
    rules = parsed.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ValueError(f"Rule pack {pack_path.name}: rules must be a non-empty list")
    return parsed, raw_text


def active_rules(rule_pack: dict) -> list[dict]:
    """Filter to rules that have a non-empty llm_check_prompt or
    forbidden_pattern. Stage 8a only activates LLM-checkable rules; for now
    that means non-empty ``llm_check_prompt``. (Forbidden-pattern rules are
    Phase 3 / M5-light, evaluated outside the LLM.)
    """

    out: list[dict] = []
    for rule in rule_pack.get("rules", []):
        if not isinstance(rule, dict):
            continue
        if not _is_rule_active(rule):
            continue
        out.append(rule)
    return out


def _llm_active_rules(rule_pack: dict) -> list[dict]:
    """Subset of active rules that have a non-empty ``llm_check_prompt``.

    Stage 8a (the cleanroom LLM reviewer) only consumes these. Phase 3's
    ``forbidden_pattern`` actuator is exposed via ``_pattern_active_rules``.
    """

    out: list[dict] = []
    for rule in rule_pack.get("rules", []):
        if not isinstance(rule, dict):
            continue
        prompt = rule.get("llm_check_prompt")
        if prompt and str(prompt).strip():
            out.append(rule)
    return out


def _pattern_active_rules(rule_pack: dict) -> list[dict]:
    """Subset of active rules that have a non-empty ``forbidden_pattern``.

    Phase 3 (M5-light) consumes these via ``lint_artifact_with_patterns``.
    A rule may be both pattern- and LLM-active; in that case both actuators
    fire and the dedup pass merges their results.
    """

    out: list[dict] = []
    for rule in rule_pack.get("rules", []):
        if not isinstance(rule, dict):
            continue
        pattern = rule.get("forbidden_pattern")
        if pattern and str(pattern).strip():
            out.append(rule)
    return out


def _format_rule_pack_table(rule_pack: dict) -> str:
    """Render LLM-active rules as a structured markdown listing for the
    reviewer prompt. Rules with ``requires_source_check: true`` are still
    listed (so the LLM sees the full pack), but the prompt instructs them to
    be skipped — Stage 8a is cleanroom and cannot ground claims in sources.
    """

    rules = _llm_active_rules(rule_pack)
    if not rules:
        return "_(rule pack has no LLM-active rules — return [].)_"
    lines: list[str] = []
    for rule in rules:
        rid = str(rule.get("id", "")).strip()
        severity = str(rule.get("severity", "")).strip()
        description = str(rule.get("description", "")).strip()
        rationale = str(rule.get("rationale", "")).strip()
        prompt = str(rule.get("llm_check_prompt", "")).strip()
        requires_source = bool(rule.get("requires_source_check", False))
        lines.append(f"### {rid} (severity: {severity})")
        if description:
            lines.append(f"- Description: {description}")
        if rationale:
            lines.append(f"- Rationale: {rationale}")
        if requires_source:
            lines.append(
                "- requires_source_check: true — flag the pattern from the "
                "artifact's own language; final source verification is "
                "deferred to Stage 8c (Phase 6)."
            )
        if prompt:
            lines.append(f"- Check: {prompt}")
        lines.append("")
    return "\n".join(lines).rstrip()


# ── cache key + on-disk cache ────────────────────────────────────────────────


def compute_review_cache_key(
    *,
    document: str,
    rule_pack_yaml: str,
    glossary_md: str,
    review_prompt_md: str,
    mode: str,
    severity_policy_version: int,
) -> str:
    """SHA-256 over the proposal-spec inputs.

    Any whitespace/comment edit in any input file invalidates the cache. The
    function takes raw strings (not paths) so callers control normalization.
    """

    if mode not in ALLOWED_REVIEW_MODES:
        raise ValueError(f"Unsupported review mode: {mode!r}")
    h = hashlib.sha256()
    for part in (
        document,
        rule_pack_yaml,
        glossary_md,
        review_prompt_md,
        mode,
        str(severity_policy_version),
    ):
        h.update(b"\x00")  # field separator to prevent boundary collisions
        h.update(part.encode("utf-8"))
    return h.hexdigest()


def _cache_dir(processing_dir: Path) -> Path:
    return processing_dir / "stage_8a_cache"


def _load_cached_review(processing_dir: Path, cache_key: str) -> dict | None:
    cache_path = _cache_dir(processing_dir) / f"{cache_key}.json"
    if not cache_path.exists():
        return None
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _save_cached_review(processing_dir: Path, cache_key: str, payload: dict) -> None:
    cache_dir = _cache_dir(processing_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{cache_key}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# ── reviewer call + parsing ──────────────────────────────────────────────────


def _build_review_prompt(
    *,
    template: str,
    stage_id: str,
    artifact: str,
    glossary: str,
    rule_pack: dict,
) -> str:
    """Substitute placeholders without using str.format — the template
    contains literal JSON examples whose `{` / `}` would confuse the
    formatter. Replace order matters: do `{artifact}` last so embedded
    placeholders inside the artifact text aren't expanded recursively.
    """

    out = template
    out = out.replace("{stage_id}", stage_id)
    out = out.replace("{glossary}", glossary.strip())
    out = out.replace("{rule_pack_table}", _format_rule_pack_table(rule_pack))
    out = out.replace("{artifact}", artifact)
    return out


def _coerce_issues(
    raw_payload,
    *,
    artifact: str,
    rule_pack: dict,
    logger: logging.Logger | None,
) -> list[ConsistencyIssue]:
    """Convert raw LLM JSON to validated ConsistencyIssue objects.

    Drops any issue that:
    - is not a JSON object;
    - has an unknown rule_id (must exist in the pack and be LLM-active);
    - has a quote not present verbatim (or after whitespace-normalization)
      in the artifact — protects against reviewer hallucinations per the
      proposal's cleanroom contract.

    Severity is **canonical from the rule pack**, not from the reviewer
    JSON. An LLM that downgrades AUTHORITY_001 from `high` to `medium`
    would otherwise silently bypass the strict-consistency gate; the rule
    definition is the single source of truth.
    """

    if not isinstance(raw_payload, list):
        if logger:
            logger.warning(
                "Stage 8a: reviewer payload is not a JSON array (got %s); discarding.",
                type(raw_payload).__name__,
            )
        return []

    # rule_id → severity (from the rule pack). Only LLM-active rules are
    # eligible — Stage 8a never emits issues for rules without an
    # `llm_check_prompt`.
    pack_severity: dict[str, str] = {}
    for rule in _llm_active_rules(rule_pack):
        rid = rule.get("id")
        sev = rule.get("severity")
        if isinstance(rid, str) and isinstance(sev, str) and sev in ALLOWED_SEVERITIES:
            pack_severity[rid] = sev

    # Build a normalized artifact for substring matching. We keep a strict
    # match (as-is) AND a whitespace-collapsed match — LLMs sometimes return
    # quotes with internal newlines collapsed. Both must succeed against the
    # corresponding artifact view.
    artifact_collapsed = re.sub(r"\s+", " ", artifact)

    issues: list[ConsistencyIssue] = []
    for idx, raw in enumerate(raw_payload):
        if not isinstance(raw, dict):
            if logger:
                logger.debug("Stage 8a: issue #%d is not an object — drop", idx)
            continue
        rule_id = str(raw.get("rule_id", "")).strip()
        reported_severity = str(raw.get("severity", "")).strip().lower()
        quote = str(raw.get("quote", "")).strip()
        issue_text = str(raw.get("issue", "")).strip()
        suggested_fix = str(raw.get("suggested_fix", "")).strip()

        if rule_id not in pack_severity:
            if logger:
                logger.debug(
                    "Stage 8a: issue #%d references unknown rule %r — drop",
                    idx,
                    rule_id,
                )
            continue

        # Always use the rule pack's severity as canonical. If the LLM
        # disagreed, log it — it's a signal the reviewer prompt or rule
        # description may need calibration, but it MUST NOT change policy.
        canonical_severity = pack_severity[rule_id]
        if (
            reported_severity
            and reported_severity in ALLOWED_SEVERITIES
            and reported_severity != canonical_severity
            and logger
        ):
            logger.info(
                "Stage 8a: reviewer reported severity=%r for %s; "
                "rule pack defines %r — using canonical.",
                reported_severity,
                rule_id,
                canonical_severity,
            )
        severity = canonical_severity

        if not quote or len(quote) < 10:
            if logger:
                logger.debug(
                    "Stage 8a: issue #%d has empty/too-short quote — drop", idx
                )
            continue
        quote_collapsed = re.sub(r"\s+", " ", quote)
        if quote not in artifact and quote_collapsed not in artifact_collapsed:
            if logger:
                logger.warning(
                    "Stage 8a: dropping hallucinated quote for rule %s "
                    "(quote not found in artifact): %r",
                    rule_id,
                    quote[:80],
                )
            continue
        family = _rule_family(rule_id) or ""
        issues.append(
            ConsistencyIssue(
                rule_id=rule_id,
                rule_family=family,
                severity=severity,
                quote=quote,
                issue=issue_text,
                suggested_fix=suggested_fix,
            )
        )
    return issues


def _count_by_severity(issues: Iterable[ConsistencyIssue]) -> dict[str, int]:
    counts = {sev: 0 for sev in ALLOWED_SEVERITIES}
    for issue in issues:
        counts[issue.severity] = counts.get(issue.severity, 0) + 1
    return counts


# ── M5-light: deterministic regex linter (Phase 3) ───────────────────────────


def _normalize_quote(quote: str) -> str:
    """Whitespace-collapsed lowercased view used as the dedup key.

    Two quotes that differ only by line-wrapping or capitalization should
    collapse to a single issue when they share the same ``rule_id``.
    """

    return re.sub(r"\s+", " ", quote).strip().lower()


def lint_artifact_with_patterns(
    stage_id: str,
    artifact_text: str,
    rule_pack: dict,
    *,
    logger: logging.Logger | None = None,
) -> list[ConsistencyIssue]:
    """Scan ``artifact_text`` against every rule's ``forbidden_pattern``.

    Phase 3 (M5-light) deterministic counterpart to the cleanroom LLM
    reviewer. One rule may match multiple times in a single artifact;
    each match becomes a separate issue and the verbatim quote is
    ``re.search().group(0)`` (no transformation).

    Severity is canonical from the rule pack — same invariant as the
    LLM-side ``_coerce_issues`` (Phase 2 fix #1). The regex is treated
    purely as a detector; metadata stays in YAML.
    """

    issues: list[ConsistencyIssue] = []
    for rule in rule_pack.get("rules", []):
        if not isinstance(rule, dict):
            continue
        pattern = rule.get("forbidden_pattern")
        if not (pattern and str(pattern).strip()):
            continue
        rule_id = rule.get("id")
        severity = rule.get("severity")
        if not isinstance(rule_id, str) or not rule_id.strip():
            continue
        if not isinstance(severity, str) or severity not in ALLOWED_SEVERITIES:
            if logger:
                logger.warning(
                    "M5-light: rule %r has invalid severity %r — skipping pattern.",
                    rule_id,
                    severity,
                )
            continue
        family = _rule_family(rule_id) or ""
        try:
            compiled = re.compile(str(pattern), re.MULTILINE)
        except re.error as exc:
            # Invalid regex in a rule pack is a setup error, not a per-rule
            # runtime hiccup. Silently skipping risks turning a typo into a
            # "stage passed with zero issues" — fine while the LLM actuator
            # rescues us, but disastrous for any future pattern-only rule.
            # Surface it as ValueError so run_consistency_review() converts
            # it into a stage `failed` outcome (same path as malformed YAML).
            raise ValueError(
                f"M5-light: invalid regex for {rule_id} in rule pack "
                f"{stage_id}: {exc}"
            ) from exc
        description = str(rule.get("description", "")).strip()
        for match in compiled.finditer(artifact_text):
            quote = match.group(0)
            if not quote.strip():
                continue
            issue_text = description or (
                f"M5-light pattern for {rule_id} fired."
            )
            issues.append(
                ConsistencyIssue(
                    rule_id=rule_id,
                    rule_family=family,
                    severity=severity,
                    quote=quote,
                    issue=issue_text,
                    suggested_fix="",  # populated by LLM merge in dedup_issues
                    source=ISSUE_SOURCE_REGEX,
                )
            )
    return issues


# Precedence ranking used by dedup_issues to choose the primary entry on
# collision. Lower rank wins. Phase 4: m1_validator is the most reliable
# (deterministic, structured JSON-space evidence), regex is verbatim
# ``re.search().group(0)``, LLM is judgment.
_SOURCE_PRECEDENCE: dict[str, int] = {
    ISSUE_SOURCE_M1_VALIDATOR: 0,
    ISSUE_SOURCE_REGEX: 1,
    ISSUE_SOURCE_LLM: 2,
}


def dedup_issues(issues: list[ConsistencyIssue]) -> list[ConsistencyIssue]:
    """Merge issues that report the same ``(rule_id, normalized_quote)``.

    Source precedence on collision (Phase 4): m1_validator > regex > llm.
    The primary entry contributes ``severity``, ``quote``, ``issue`` and
    ``source``; the secondary's ``suggested_fix`` is merged in when the
    primary has none, and the secondary's ``issue`` narrative is used as
    a fallback if the primary's is empty.

    Order is preserved by first-occurrence of each key, so the report's
    ordering remains predictable across runs.
    """

    seen: dict[tuple[str, str], int] = {}
    result: list[ConsistencyIssue] = []
    for issue in issues:
        key = (issue.rule_id, _normalize_quote(issue.quote))
        if key not in seen:
            seen[key] = len(result)
            result.append(issue)
            continue
        existing = result[seen[key]]
        rank_existing = _SOURCE_PRECEDENCE.get(existing.source, 99)
        rank_new = _SOURCE_PRECEDENCE.get(issue.source, 99)
        primary, secondary = (
            (existing, issue) if rank_existing <= rank_new else (issue, existing)
        )
        merged = ConsistencyIssue(
            rule_id=primary.rule_id,
            rule_family=primary.rule_family,
            severity=primary.severity,
            quote=primary.quote,
            issue=primary.issue or secondary.issue,
            suggested_fix=primary.suggested_fix or secondary.suggested_fix,
            source=primary.source,
            # T25: if either entry already carries a post-patch status
            # (Stage 8b ran and pre-merged it back into the issue list),
            # the primary's verdict wins; fall back to the secondary's so
            # status is not lost on a dedup-time collision.
            post_patch_status=primary.post_patch_status or secondary.post_patch_status,
        )
        result[seen[key]] = merged
    return result


def review_artifact(
    stage_id: str,
    path: Path,
    *,
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
    rule_packs_dir: Path,
    glossary_path: Path,
    processing_dir: Path,
    mode: str = REVIEW_MODE_INTERNAL,
    call_claude_fn: Callable[..., str | None] | None = None,
) -> ReviewResult:
    """Run a cleanroom consistency review of an artifact.

    Always returns a ``ReviewResult``. ``result.error`` is set when the LLM
    call failed; the caller (orchestrator) decides whether to fail the stage.
    """

    if mode not in ALLOWED_REVIEW_MODES:
        raise ValueError(f"Unsupported review mode: {mode!r}")
    if not path.exists():
        raise FileNotFoundError(f"Artifact not found: {path}")
    if not glossary_path.exists():
        raise FileNotFoundError(f"Glossary not found: {glossary_path}")

    rule_pack, rule_pack_yaml = load_rule_pack(stage_id, rule_packs_dir)

    # Short-circuit: if the rule pack has no LLM-active rules (e.g. Stage 5
    # in Phase 2 — declared but unfilled), there is nothing for the cleanroom
    # reviewer to check. Calling the LLM anyway burns a Claude call and can
    # hard-fail the stage on a transient timeout. Return an empty result with
    # an explanatory note so run_consistency_review() writes a clear report.
    llm_rules = _llm_active_rules(rule_pack)
    if not llm_rules:
        logger.info(
            "Stage 8a: rule pack for %s has no LLM-active rules — "
            "skipping reviewer call.",
            stage_id,
        )
        return ReviewResult(
            issues=[],
            counts={sev: 0 for sev in ALLOWED_SEVERITIES},
            cache_key="",
            cache_hit=False,
            error=None,
            raw_response=(
                "Skipped: rule pack has no rules with a non-empty "
                "llm_check_prompt. Populate llm_check_prompt fields to "
                "activate Stage 8a for this stage."
            ),
        )

    glossary_md = glossary_path.read_text(encoding="utf-8")
    review_prompt_md = load_prompt("stage_8a_review", prompts_dir)

    # Strip any previously inserted consistency banner BEFORE anything else.
    # Otherwise:
    #   - the cache key would change between runs even though the artifact's
    #     content is identical (banner reinserted by run_consistency_review);
    #   - the reviewer would see the banner as if it were part of the
    #     analytical content;
    #   - quote validation could match against banner text.
    raw_artifact_text = path.read_text(encoding="utf-8")
    artifact_text = strip_warning_banner(raw_artifact_text)

    cache_key = compute_review_cache_key(
        document=artifact_text,
        rule_pack_yaml=rule_pack_yaml,
        glossary_md=glossary_md,
        review_prompt_md=review_prompt_md,
        mode=mode,
        severity_policy_version=SEVERITY_POLICY_VERSION,
    )

    cached = _load_cached_review(processing_dir, cache_key)
    if cached is not None:
        # Re-validate cached issues against the current artifact: a cache hit
        # only makes sense when the inputs are identical, but we still want
        # to defend against a corrupt cache file with mismatched content.
        try:
            issues = _coerce_issues(
                cached.get("issues_raw", []),
                artifact=artifact_text,
                rule_pack=rule_pack,
                logger=logger,
            )
            counts = _count_by_severity(issues)
            logger.info(
                "Stage 8a: cache hit for %s (%s) — %d issue(s)",
                stage_id,
                cache_key[:12],
                len(issues),
            )
            return ReviewResult(
                issues=issues,
                counts=counts,
                cache_key=cache_key,
                cache_hit=True,
                raw_response=cached.get("raw_response"),
            )
        except Exception as exc:  # noqa: BLE001 — defensive against malformed cache
            logger.warning(
                "Stage 8a: corrupt cache entry %s, re-running review: %r",
                cache_key[:12],
                exc,
            )

    prompt = _build_review_prompt(
        template=review_prompt_md,
        stage_id=stage_id,
        artifact=artifact_text,
        glossary=glossary_md,
        rule_pack=rule_pack,
    )

    claude_fn = call_claude_fn or call_claude
    # Reviewer model: use the synthesize-task model (sonnet/opus depending on
    # quality). The reviewer needs strong reasoning even in optimal mode, but
    # we don't burn opus when the user asked for a fast run.
    _effort, _model = core_support._qp(args, "synthesize")
    timeout = getattr(args, "timeout", core_support.CLAUDE_TIMEOUT)

    logger.info(
        "Stage 8a: running cleanroom review for %s (model=%s, effort=%s)",
        stage_id,
        _model,
        _effort,
    )
    response = claude_fn(
        prompt,
        model=_model,
        timeout=timeout,
        logger=logger,
        effort=_effort,
    )
    if not response:
        return ReviewResult(
            issues=[],
            counts={sev: 0 for sev in ALLOWED_SEVERITIES},
            cache_key=cache_key,
            cache_hit=False,
            error="reviewer call returned no response",
            raw_response=None,
        )

    parsed = extract_json_from_response(response)
    if parsed is None:
        return ReviewResult(
            issues=[],
            counts={sev: 0 for sev in ALLOWED_SEVERITIES},
            cache_key=cache_key,
            cache_hit=False,
            error="reviewer response is not valid JSON",
            raw_response=response,
        )

    issues = _coerce_issues(
        parsed,
        artifact=artifact_text,
        rule_pack=rule_pack,
        logger=logger,
    )
    counts = _count_by_severity(issues)

    _save_cached_review(
        processing_dir,
        cache_key,
        {
            "stage_id": stage_id,
            "artifact_path": str(path),
            "issues_raw": parsed if isinstance(parsed, list) else [],
            "raw_response": response,
        },
    )

    return ReviewResult(
        issues=issues,
        counts=counts,
        cache_key=cache_key,
        cache_hit=False,
        raw_response=response,
    )


# ── report rendering ─────────────────────────────────────────────────────────


def _sanity_report_path(artifact_path: Path) -> Path:
    return artifact_path.parent / f"{artifact_path.stem} Sanity-check Report.md"


def render_sanity_report(
    *,
    stage_id: str,
    artifact_path: Path,
    result: ReviewResult,
    language: str,
) -> str:
    """Render the Sanity-check Report markdown.

    Format (described in docs/STAGE_CONTRACTS.md § Stage 8a):
    1. H1 title.
    2. Metadata table (artifact, stage, cache key prefix).
    3. Severity counts table.
    4. Optional reviewer-error notice.
    5. Issues list, ordered by severity (high → low), each as an H2 block.
    """

    is_ru = language == "ru"
    title = (
        f"Sanity-check Report — {artifact_path.name}"
        if not is_ru
        else f"Отчёт о проверке консистентности — {artifact_path.name}"
    )
    summary_label = "Severity counts" if not is_ru else "Сводка по серьёзности"
    no_issues_label = (
        "No internal-consistency issues detected by Stage 8a (cleanroom mode)."
        if not is_ru
        else "Stage 8a (cleanroom) не обнаружил внутренних нестыковок."
    )
    error_label = (
        "Reviewer error — issues list may be incomplete:"
        if not is_ru
        else "Ошибка ревьюера — список нестыковок может быть неполным:"
    )

    lines: list[str] = [f"# {title}", ""]
    lines.append(f"- **Stage:** `{stage_id}`")
    lines.append(f"- **Artifact:** `{artifact_path.name}`")
    lines.append(f"- **Cache key:** `{result.cache_key[:16]}…`")
    lines.append(f"- **Mode:** internal (cleanroom)")
    lines.append("")

    if result.error:
        lines.append(f"> ⚠️ {error_label} {result.error}")
        lines.append("")

    counts = result.counts
    lines.append(f"## {summary_label}")
    lines.append("")
    lines.append("| Severity | Count |")
    lines.append("|---|---|")
    for sev in ALLOWED_SEVERITIES:
        lines.append(f"| {sev} | {counts.get(sev, 0)} |")
    lines.append("")

    if not result.issues:
        lines.append(no_issues_label)
        lines.append("")
        return "\n".join(lines)

    sorted_issues = sorted(
        result.issues,
        key=lambda i: (SEVERITY_ORDER.get(i.severity, 99), i.rule_id),
    )
    issues_label = "Issues" if not is_ru else "Нестыковки"
    resolved_label = (
        "Resolved by patch" if not is_ru else "Устранены патчем"
    )
    quote_label = "Quote" if not is_ru else "Цитата"
    suggestion_label = "Suggested fix" if not is_ru else "Предлагаемая правка"
    source_label = "Source" if not is_ru else "Источник"
    status_label = "Status" if not is_ru else "Статус"

    # T25: split issues into the main "Issues" section and the trailing
    # "Resolved by patch" section. Resolved entries are kept in the
    # report so the operator can audit what Stage 8b changed, but they
    # do not pollute the active-issues list.
    active_issues = [i for i in sorted_issues if i.post_patch_status != POST_PATCH_STATUS_RESOLVED]
    resolved_issues = [i for i in sorted_issues if i.post_patch_status == POST_PATCH_STATUS_RESOLVED]

    def _render_issue_block(idx: int, issue: ConsistencyIssue) -> None:
        lines.append(
            f"### {idx}. `{issue.rule_id}` — {issue.severity.upper()}"
        )
        lines.append("")
        # Phase 3: surface which actuator (regex linter or cleanroom LLM)
        # raised this issue — operators reading the report need to know
        # whether the finding is a deterministic pattern hit or a model
        # judgment they should weight differently.
        lines.append(f"**{source_label}:** `{issue.source}`")
        lines.append("")
        # T25: post-patch status — render only when Stage 8b set one.
        # Format per T25 table, with optional reason suffix encoded as
        # ``"<status>: <reason>"`` in the stored field.
        if issue.post_patch_status:
            status_value = issue.post_patch_status
            reason: str = ""
            if ":" in status_value:
                head, _, tail = status_value.partition(":")
                status_value = head.strip()
                reason = tail.strip()
            if status_value == POST_PATCH_STATUS_RESOLVED:
                rendered = "✅ resolved (Stage 8b)"
            elif status_value == POST_PATCH_STATUS_MARKDOWN_ANNOTATED:
                rendered = (
                    "⚠️ markdown_annotated — JSON-level issue persists; "
                    "manual fix required"
                    if not is_ru
                    else "⚠️ markdown_annotated — JSON-level проблема "
                    "сохраняется; нужна ручная правка"
                )
            elif status_value == POST_PATCH_STATUS_PATCH_REJECTED:
                base = "❌ patch_rejected"
                rendered = f"{base} ({reason})" if reason else base
            elif status_value == POST_PATCH_STATUS_SKIPPED:
                rendered = (
                    "⏸ patch available but skipped (--review-only)"
                    if not is_ru
                    else "⏸ патч доступен, но пропущен (--review-only)"
                )
            else:
                rendered = status_value
            lines.append(f"**{status_label}:** {rendered}")
            lines.append("")
        if issue.issue:
            lines.append(issue.issue)
            lines.append("")
        if issue.quote:
            lines.append(f"**{quote_label}:**")
            lines.append("")
            for q_line in issue.quote.splitlines() or [issue.quote]:
                lines.append(f"> {q_line}")
            lines.append("")
        if issue.suggested_fix:
            lines.append(f"**{suggestion_label}:** {issue.suggested_fix}")
            lines.append("")

    if active_issues:
        lines.append(f"## {issues_label}")
        lines.append("")
        for idx, issue in enumerate(active_issues, 1):
            _render_issue_block(idx, issue)
    if resolved_issues:
        lines.append(f"## {resolved_label}")
        lines.append("")
        for idx, issue in enumerate(resolved_issues, 1):
            _render_issue_block(idx, issue)
    return "\n".join(lines).rstrip() + "\n"


# ── banner I/O ───────────────────────────────────────────────────────────────


def strip_warning_banner(text: str) -> str:
    """Remove a previously inserted consistency banner (if any). Idempotent."""

    return _BANNER_BLOCK_RE.sub("", text, count=1)


def _build_banner(result: ReviewResult, language: str) -> str:
    is_ru = language == "ru"
    high = result.counts.get("high", 0)
    medium = result.counts.get("medium", 0)
    low = result.counts.get("low", 0)
    if is_ru:
        body = (
            f"> ⚠️ **ВНИМАНИЕ — обнаружены потенциальные нестыковки.** "
            f"Stage 8a (cleanroom) нашёл `high={high}`, `medium={medium}`, `low={low}`. "
            f"Подробности см. в файле `Sanity-check Report.md` рядом с этим артефактом. "
            f"Документ сохранён, но требует ручной проверки перед использованием."
        )
    else:
        body = (
            f"> ⚠️ **WARNING — potential internal inconsistencies detected.** "
            f"Stage 8a (cleanroom) found `high={high}`, `medium={medium}`, `low={low}`. "
            f"See the adjacent `Sanity-check Report.md` for details. "
            f"The artifact is preserved but requires manual verification before use."
        )
    return f"{BANNER_START}\n{body}\n{BANNER_END}\n\n"


def apply_warning_banner(text: str, result: ReviewResult, language: str) -> str:
    """Insert the consistency banner at the very top of the artifact.

    Existing banners (from prior runs) are stripped first so banners never
    stack across re-runs.
    """

    cleaned = strip_warning_banner(text)
    return _build_banner(result, language) + cleaned


# ── orchestrator-level entry point ───────────────────────────────────────────


def run_consistency_review(
    *,
    stage_id: str,
    artifact_path: Path,
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
    rule_packs_dir: Path,
    glossary_path: Path,
    precomputed_issues: Iterable[ConsistencyIssue] = (),
) -> ReviewOutcome:
    """End-to-end review for a freshly produced artifact.

    Side effects:
    - writes `<artifact-stem> Sanity-check Report.md` next to the artifact;
    - rewrites the artifact with an updated banner (or no banner) per the
      severity policy;
    - reads/writes the Stage 8a cache under
      ``args.processing_dir/stage_8a_cache/``.

    ``precomputed_issues`` (Phase 4 / T8): issues produced by a
    deterministic pre-stage actuator BEFORE Stage 8a runs. The canonical
    user is Stage 3's M1 validator, which surfaces NUMERIC / ENTITY /
    METHODOLOGY findings as ConsistencyIssue records with
    ``source="m1_validator"``. The contract is strict: these must be
    typed ConsistencyIssue values, already canonicalised by an actuator
    that is part of the consistency-guards system — this parameter is
    NOT a generic dump for ad-hoc issues from arbitrary code paths.
    Precomputed issues participate in the same dedup/severity/banner
    pipeline as regex + LLM issues; in dedup collisions they take
    precedence over regex and LLM entries (m1_validator > regex > llm).

    Returns a ``ReviewOutcome`` describing the resulting status:

    - ``"failed"`` — strict mode + high issues, OR reviewer call failed
      (per Phase 2 policy: hard-fail the stage).
    - ``"completed_with_warnings"`` — high issues found in default mode.
    - ``"completed"`` — no high issues, OR ``--accept-high-severity`` set.
    - ``skipped=True`` — review disabled via ``--no-consistency-review`` or
      stage has no active actuators AND no precomputed_issues were
      supplied.
    """

    if getattr(args, "no_consistency_review", False):
        logger.info("Stage 8a skipped for %s (--no-consistency-review)", stage_id)
        return ReviewOutcome(
            status="completed",
            result=None,
            report_path=None,
            skipped=True,
            skip_reason="--no-consistency-review",
        )

    processing_dir: Path = args.processing_dir

    # Materialise precomputed issues once — used both in the skip-decision
    # below and in the final merge. Iterables are accepted by the public
    # signature, but we consume them eagerly to avoid surprises.
    precomputed_list: list[ConsistencyIssue] = list(precomputed_issues)

    # Pre-flight: load the pack to inspect actuators. Phase 3 generalised
    # the Phase 2 short-circuit — we skip only when neither a
    # ``forbidden_pattern`` nor an ``llm_check_prompt`` is filled anywhere
    # in the pack. Phase 4 (T9) tightens that further: also keep going if
    # the caller supplied precomputed_issues (M1 validator output), so an
    # M1-only stage doesn't lose its findings to a stale skip-branch.
    try:
        rule_pack, _ = load_rule_pack(stage_id, rule_packs_dir)
    except (FileNotFoundError, ValueError, yaml.YAMLError) as exc:
        logger.error("Stage 8a setup error for %s: %r", stage_id, exc)
        return ReviewOutcome(status="failed", result=None, report_path=None)
    pattern_rules = _pattern_active_rules(rule_pack)
    llm_rules = _llm_active_rules(rule_pack)
    if not pattern_rules and not llm_rules and not precomputed_list:
        logger.info(
            "Stage 8a skipped for %s — rule pack has no active actuators "
            "and no precomputed issues were supplied.",
            stage_id,
        )
        return ReviewOutcome(
            status="completed",
            result=None,
            report_path=None,
            skipped=True,
            skip_reason="empty rule pack (no llm_check_prompt fields)",
        )

    # Phase 3 — regex preflight runs against the same banner-stripped view
    # the LLM reviewer will see, so quotes from both sources line up for
    # the dedup pass. We rebuild the stripped view here even though
    # review_artifact() does the same internally; otherwise the pattern
    # could match against a previously inserted banner.
    raw_artifact_text = artifact_path.read_text(encoding="utf-8")
    artifact_text_for_lint = strip_warning_banner(raw_artifact_text)
    regex_issues: list[ConsistencyIssue] = []
    if pattern_rules:
        try:
            regex_issues = lint_artifact_with_patterns(
                stage_id,
                artifact_text_for_lint,
                rule_pack,
                logger=logger,
            )
        except ValueError as exc:
            # Same shape as malformed-YAML setup errors above: a misconfigured
            # rule pack must not pass silently.
            logger.error("Stage 8a / M5-light setup error for %s: %r", stage_id, exc)
            return ReviewOutcome(status="failed", result=None, report_path=None)
        logger.info(
            "Stage 8a / M5-light: %d regex issue(s) for %s.",
            len(regex_issues),
            stage_id,
        )

    if llm_rules:
        try:
            result = review_artifact(
                stage_id,
                artifact_path,
                args=args,
                logger=logger,
                prompts_dir=prompts_dir,
                rule_packs_dir=rule_packs_dir,
                glossary_path=glossary_path,
                processing_dir=processing_dir,
            )
        except (FileNotFoundError, ValueError, yaml.YAMLError) as exc:
            # Configuration-level failure — no rule pack, malformed YAML, etc.
            # These are programmer/setup errors, not transient failures, so we
            # surface them as a stage failure rather than retry.
            logger.error("Stage 8a setup error for %s: %r", stage_id, exc)
            return ReviewOutcome(
                status="failed",
                result=None,
                report_path=None,
            )
    else:
        # Pattern-only stage (no llm_check_prompt anywhere). Build a synthetic
        # review result so the rest of the pipeline (report, banner, severity
        # policy) still runs unchanged.
        result = ReviewResult(
            issues=[],
            counts={sev: 0 for sev in ALLOWED_SEVERITIES},
            cache_key="",
            cache_hit=False,
            error=None,
            raw_response=(
                "M5-light only: rule pack has no LLM-active rules; "
                "regex preflight was the sole actuator."
            ),
        )

    # Merge M1 (precomputed), regex, and LLM issues for the report. Order
    # matches the dedup precedence ranking (m1_validator > regex > llm)
    # so the first-occurrence preservation and the source-rank tie-break
    # agree, and so the report's row order is stable across runs.
    merged_issues = dedup_issues(
        precomputed_list + regex_issues + list(result.issues)
    )
    merged_counts = _count_by_severity(merged_issues)
    result = ReviewResult(
        issues=merged_issues,
        counts=merged_counts,
        cache_key=result.cache_key,
        cache_hit=result.cache_hit,
        error=result.error,
        raw_response=result.raw_response,
    )

    if result.error:
        # Per user choice: hard-fail the stage on reviewer-call failure.
        logger.error(
            "Stage 8a: reviewer call failed for %s (%s)", stage_id, result.error
        )
        # Still write a report so the operator can see WHY the stage failed,
        # without leaving the artifact silently un-reviewed.
        report_text = render_sanity_report(
            stage_id=stage_id,
            artifact_path=artifact_path,
            result=result,
            language=getattr(args, "language", "en"),
        )
        report_path = _sanity_report_path(artifact_path)
        report_path.write_text(report_text, encoding="utf-8")
        return ReviewOutcome(
            status="failed",
            result=result,
            report_path=report_path,
        )

    # Always write the report (even if zero issues — caller may diff across runs).
    report_text = render_sanity_report(
        stage_id=stage_id,
        artifact_path=artifact_path,
        result=result,
        language=getattr(args, "language", "en"),
    )
    report_path = _sanity_report_path(artifact_path)
    report_path.write_text(report_text, encoding="utf-8")

    has_high = result.counts.get("high", 0) > 0
    accept_high = getattr(args, "accept_high_severity", False)
    strict = getattr(args, "strict_consistency", False)

    # Banner management — always strip first so re-runs are idempotent.
    artifact_text = artifact_path.read_text(encoding="utf-8")
    cleaned = strip_warning_banner(artifact_text)
    if has_high and not accept_high:
        new_text = apply_warning_banner(
            cleaned, result, getattr(args, "language", "en")
        )
    else:
        new_text = cleaned
    if new_text != artifact_text:
        artifact_path.write_text(new_text, encoding="utf-8")

    if has_high and strict:
        logger.error(
            "Stage 8a: %d high-severity issue(s) found in %s under "
            "--strict-consistency — stage failed.",
            result.counts.get("high", 0),
            stage_id,
        )
        return ReviewOutcome(
            status="failed",
            result=result,
            report_path=report_path,
            has_high=True,
        )
    if has_high and not accept_high:
        logger.warning(
            "Stage 8a: %d high-severity issue(s) found in %s — banner inserted, "
            "stage marked completed_with_warnings.",
            result.counts.get("high", 0),
            stage_id,
        )
        return ReviewOutcome(
            status="completed_with_warnings",
            result=result,
            report_path=report_path,
            has_high=True,
        )
    if has_high and accept_high:
        logger.info(
            "Stage 8a: %d high-severity issue(s) accepted via "
            "--accept-high-severity for %s.",
            result.counts.get("high", 0),
            stage_id,
        )
    else:
        total = sum(result.counts.values())
        logger.info(
            "Stage 8a: %d issue(s) total for %s (no high-severity).",
            total,
            stage_id,
        )
    return ReviewOutcome(
        status="completed",
        result=result,
        report_path=report_path,
        has_high=has_high,
    )
