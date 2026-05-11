#!/usr/bin/env python3
"""
Stage 8b — Internal Consistency Auto-Patch (markdown-annotation only).

Phase 5 PR-1 of the consistency-guards plan from
``docs/consistency_guards_proposal.md`` (rev. 5.3+).

This module is the Stage-8a → Stage-8b counterpart: it consumes a
``ReviewResult`` from ``stages_review.run_consistency_review`` together
with the underlying artifact, classifies each ``ConsistencyIssue``
against the T21 routing table, and either

* emits a ``<artifact-stem> Patch Diff.md`` artifact (review-only, the
  default — patches are NOT applied), or
* transactionally applies markdown-annotation patches with snapshot /
  restore semantics (``--apply-patches``).

PR-1 scope per the proposal §«Phase 5 — Stage 8b (auto-patch) —
переработанный план»:

* T21 routes implemented here (three of four):
    - ``m1_markdown_note``      — source=m1_validator + NUMERIC_001
    - ``llm_suggested_patch``   — source=llm + non-empty suggested_fix
    - ``regex_markdown_patch``  — source=regex + non-empty suggested_fix
* T22 — short transactional chain (markdown-only): snapshot → apply
  markdown insertions → citation validation + regex lint + Stage 8a
  re-review → rollback on any fail.
* T25 — ``post_patch_status`` threaded back into the merged issue list
  so ``render_sanity_report`` shows the per-issue verdict.

OUT OF SCOPE (PR-2 — separate session):

* ``m1_json_patch`` (T20 JSON-level branch for ENTITY_001 unref /
  METHODOLOGY_001 empty-dup), transactional payload mutation, 3b
  rerender. The route constant is reserved here as a guard so the PR-2
  implementation lands without renaming.
"""

from __future__ import annotations

import logging
import re
import shutil
import time
import uuid
from argparse import Namespace
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Iterable

import yaml

from core_support import validate_citation_artifact
from stages_review import (
    ALLOWED_POST_PATCH_STATUSES,
    ALLOWED_SEVERITIES,
    BANNER_START,
    ConsistencyIssue,
    ISSUE_SOURCE_LLM,
    ISSUE_SOURCE_M1_VALIDATOR,
    ISSUE_SOURCE_REGEX,
    POST_PATCH_STATUS_MARKDOWN_ANNOTATED,
    POST_PATCH_STATUS_PATCH_REJECTED,
    POST_PATCH_STATUS_SKIPPED,
    ReviewResult,
    SEVERITY_ORDER,
    _count_by_severity,
    _sanity_report_path,
    apply_warning_banner,
    lint_artifact_with_patterns,
    load_rule_pack,
    render_sanity_report,
    review_artifact,
    strip_warning_banner,
)


# ── route identifiers (T21) ──────────────────────────────────────────────────

PATCH_ROUTE_M1_MARKDOWN_NOTE = "m1_markdown_note"
PATCH_ROUTE_LLM_SUGGESTED_PATCH = "llm_suggested_patch"
PATCH_ROUTE_REGEX_MARKDOWN_PATCH = "regex_markdown_patch"
# Reserved for PR-2. classify_route never returns this value yet; running
# any apply-mode logic against it must hard-fail rather than silently
# fall through to markdown-only handling.
PATCH_ROUTE_M1_JSON_PATCH = "m1_json_patch"

PR1_MARKDOWN_ROUTES: tuple[str, ...] = (
    PATCH_ROUTE_M1_MARKDOWN_NOTE,
    PATCH_ROUTE_LLM_SUGGESTED_PATCH,
    PATCH_ROUTE_REGEX_MARKDOWN_PATCH,
)


# ── outcome data types ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class PatchDecision:
    """One issue's verdict from ``run_consistency_patcher``.

    A decision exists for every routable issue (any of the three PR-1
    markdown routes). Issues with no route get no decision and are not
    touched by the patcher — they keep ``post_patch_status=None``.
    """

    issue: ConsistencyIssue
    route: str
    # Pre-patch fragment ("old_segment") and the post-patch fragment
    # ("new_segment"). Captured BEFORE the apply step so the Patch Diff
    # can render even when the chain rolls back.
    old_segment: str
    new_segment: str
    # Final verdict, one of ALLOWED_POST_PATCH_STATUSES. ``skipped`` for
    # review-only; ``markdown_annotated`` on successful apply; in PR-1 we
    # never emit ``resolved`` (that's the m1_json_patch route — PR-2).
    status: str
    # Free-form reason text (e.g. rollback cause for ``patch_rejected``).
    reason: str = ""


@dataclass
class PatchOutcome:
    """High-level result returned to the orchestrator.

    ``updated_result`` is set when at least one decision changed an
    issue's ``post_patch_status``; the orchestrator then re-renders the
    Sanity-check Report from it. ``patch_diff_path`` points to the
    rendered Patch Diff artifact (always written when at least one
    routable issue was found).
    """

    status: str
    decisions: list[PatchDecision] = field(default_factory=list)
    patch_diff_path: Path | None = None
    updated_result: ReviewResult | None = None
    snapshot_dir: Path | None = None
    skipped: bool = False
    skip_reason: str | None = None


# ── routing (T21) ────────────────────────────────────────────────────────────


def classify_route(issue: ConsistencyIssue) -> str | None:
    """Return the PR-1 route name for ``issue``, or ``None`` when no
    route applies.

    Routing table per T21 (PR-1 subset, top-down priority):

    * ``m1_markdown_note``     — M1 validator NUMERIC_001 (markdown-only
      annotation; JSON stays untouched per T20).
    * ``llm_suggested_patch``  — Stage 8a LLM finding with a non-empty
      ``suggested_fix``; covers the three T38 templates (METHODOLOGY
      semantic dup, UNKNOWN_SPECIFICITY prose-contradiction, ENTITY
      slash-merged row).
    * ``regex_markdown_patch`` — M5-light regex hit that carried a
      non-empty ``suggested_fix`` after dedup-merge with an LLM finding
      (T13: regex-only entries without an LLM-supplied fix skip).

    Anything else (including M1 ENTITY_001 / METHODOLOGY_001 — those
    belong to PR-2's ``m1_json_patch`` route, or stay report-only) gets
    ``None``.
    """

    if issue.source == ISSUE_SOURCE_M1_VALIDATOR and issue.rule_id == "NUMERIC_001":
        return PATCH_ROUTE_M1_MARKDOWN_NOTE
    if issue.source == ISSUE_SOURCE_LLM and issue.suggested_fix.strip():
        return PATCH_ROUTE_LLM_SUGGESTED_PATCH
    if issue.source == ISSUE_SOURCE_REGEX and issue.suggested_fix.strip():
        return PATCH_ROUTE_REGEX_MARKDOWN_PATCH
    return None


# ── markdown patch construction ──────────────────────────────────────────────


def _build_annotation(issue: ConsistencyIssue, *, route: str, language: str) -> str:
    """Return the blockquote-style warning to insert under the matched
    quote. Format is consistent across routes so the Patch Diff diff
    blocks stay uniform.
    """

    is_ru = language == "ru"
    text = issue.suggested_fix.strip()
    if not text:
        # Only NUMERIC_001 can land here with an empty suggested_fix —
        # M1 normally fills it in but we guard against a degenerate
        # finding rather than crashing the patcher.
        if is_ru:
            text = "обнаружена потенциальная нестыковка — требует ручной проверки"
        else:
            text = "potential inconsistency detected — manual verification required"
    return f"> ⚠️ {text}"


_TRAILING_NEWLINE_RE = re.compile(r"\r?\n$")

# Anchor heuristic for the m1_markdown_note route per T20: M1 NUMERIC
# findings carry a synthetic JSON-space quote
# ("shareholders[].share_pct sum = 105.00% (expected 100% ±0.5)") that
# is NOT a substring of the rendered markdown, so the generic quote
# anchor cannot land. The proposal directs the patcher to insert the
# warning "рядом с shareholder таблицей" or to replace "**Итого: NN%**".
# We search for the misleading total row first; that's the line the
# operator most needs to see annotated.
_NUMERIC_TOTAL_ANCHOR_RE = re.compile(
    r"(?im)^.*\b(итого|итого:|итого\.|total|total:|total\.)\b.*$"
)


def _locate_anchor(artifact_text: str, quote: str) -> tuple[int, int] | None:
    """Locate the line-aligned span in ``artifact_text`` covered by
    ``quote``. Returns ``(line_start, line_end_exclusive)`` of the
    matched block in the original text (newline-keeping line indexes),
    or ``None`` when the quote cannot be anchored.

    Tolerates the same whitespace-collapsed match Stage 8a already
    accepts in ``_coerce_issues``, by falling back to the first line of
    the quote when an exact match fails — that's the worst-case anchor
    for an LLM that joined wrapped lines.
    """

    if not quote.strip():
        return None

    idx = artifact_text.find(quote)
    if idx >= 0:
        line_start = artifact_text.rfind("\n", 0, idx) + 1
        end = idx + len(quote)
        nl = artifact_text.find("\n", end)
        line_end = len(artifact_text) if nl < 0 else nl + 1
        return line_start, line_end

    quote_lines = [ql for ql in quote.splitlines() if ql.strip()]
    if not quote_lines:
        return None
    # Try the longest fragment first — it's the most discriminating.
    fragment = max(quote_lines, key=len).strip()
    idx = artifact_text.find(fragment)
    if idx < 0:
        return None
    line_start = artifact_text.rfind("\n", 0, idx) + 1
    end = idx + len(fragment)
    nl = artifact_text.find("\n", end)
    line_end = len(artifact_text) if nl < 0 else nl + 1
    return line_start, line_end


def _locate_numeric_total_anchor(
    artifact_text: str,
) -> tuple[int, int] | None:
    """Find the markdown row most likely representing the shareholders'
    total — that is the line the M1 NUMERIC_001 annotation should sit
    next to per T20. Returns ``None`` when no such row exists; the
    caller then degrades the decision to ``patch_rejected``.
    """

    match = _NUMERIC_TOTAL_ANCHOR_RE.search(artifact_text)
    if match is None:
        return None
    start = match.start()
    line_start = artifact_text.rfind("\n", 0, start) + 1
    end = match.end()
    nl = artifact_text.find("\n", end)
    line_end = len(artifact_text) if nl < 0 else nl + 1
    return line_start, line_end


def _locate_anchor_for_route(
    artifact_text: str,
    *,
    issue: ConsistencyIssue,
    route: str,
) -> tuple[int, int] | None:
    """Route-dispatched anchor lookup.

    ``m1_markdown_note`` cannot rely on ``issue.quote`` because M1
    NUMERIC findings synthesise the quote in JSON-space. For that route
    we anchor on the misleading total row in the markdown (T20). All
    other routes ride on the LLM/regex quote, which by Stage 8a's
    cleanroom contract is guaranteed to be a substring of the artifact.
    """

    if route == PATCH_ROUTE_M1_MARKDOWN_NOTE:
        return _locate_numeric_total_anchor(artifact_text)
    return _locate_anchor(artifact_text, issue.quote)


def _build_patch_segments(
    artifact_text: str,
    *,
    issue: ConsistencyIssue,
    route: str,
    language: str,
) -> tuple[str, str, str, str] | None:
    """Compute ``(patched_text, old_segment, new_segment, annotation)``
    for an issue.

    The old segment is the original line(s) covered by ``issue.quote``.
    The new segment is the original lines + the inserted annotation
    block. We never replace the matched lines — Stage 8b is annotation-
    first; the source quote is preserved verbatim so the operator can
    locate the original context. ``None`` is returned when the quote
    cannot be anchored (the route silently degrades to skipped with a
    reason).

    Idempotency: if the artifact already contains the annotation
    immediately under the anchor, the function returns the original
    text and equal old/new segments so the Patch Diff renderer can
    surface "no-op" without claiming a change.
    """

    annotation = _build_annotation(issue, route=route, language=language)
    anchor = _locate_anchor_for_route(artifact_text, issue=issue, route=route)
    if anchor is None:
        return None
    line_start, line_end = anchor
    matched = artifact_text[line_start:line_end]
    # Strip trailing newline for diff readability; preserved separately
    # when stitching the patched text below.
    matched_stripped = _TRAILING_NEWLINE_RE.sub("", matched)
    after_text = artifact_text[line_end:]
    # Idempotency: when the annotation is already present under the
    # anchor, the artifact is unchanged. Return EQUAL old/new segments
    # so the Patch Diff renderer surfaces "no-op" rather than spurious
    # insertions on every re-run (review-only mode runs every Stage 8a
    # invocation; mistakenly diffing a no-op as an insertion would make
    # cross-run Patch Diff comparison noisy).
    if after_text.startswith(annotation + "\n") or after_text.startswith(annotation):
        return artifact_text, matched_stripped, matched_stripped, annotation

    insertion = annotation + "\n"
    patched_text = (
        artifact_text[:line_end] + insertion + after_text
    )
    new_segment = matched_stripped + "\n" + annotation
    return patched_text, matched_stripped, new_segment, annotation


# ── snapshot lifecycle (T22) ─────────────────────────────────────────────────


def _snapshots_root(processing_dir: Path) -> Path:
    return processing_dir / "stage_8b_snapshots"


def _new_snapshot_dir(processing_dir: Path) -> Path:
    """Allocate a fresh snapshot directory. Naming is `{ts}_{shortuuid}/`
    so directory order matches creation order on case-sensitive FS.
    """

    root = _snapshots_root(processing_dir)
    root.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    snap_dir = root / f"{ts}_{uuid.uuid4().hex[:8]}"
    snap_dir.mkdir(parents=True, exist_ok=False)
    return snap_dir


def _save_snapshot(snapshot_dir: Path, *paths: Path) -> None:
    """Copy each existing file in ``paths`` into ``snapshot_dir`` keeping
    only the basename. Missing files are silently skipped — a snapshot
    captures the state at the moment of invocation, including absences.
    """

    for src in paths:
        if src is None or not src.exists():
            continue
        shutil.copy2(src, snapshot_dir / src.name)


def _restore_snapshot(snapshot_dir: Path, *paths: Path) -> None:
    """Restore each ``paths`` file from ``snapshot_dir`` if a snapshot
    copy exists. Missing snapshots are silently skipped: this happens
    when the file did not yet exist at snapshot time (e.g. a brand-new
    Sanity-check Report — restoring a non-existent original means
    deleting any new file the patcher wrote).
    """

    for dst in paths:
        if dst is None:
            continue
        snap = snapshot_dir / dst.name
        if snap.exists():
            shutil.copy2(snap, dst)
        elif dst.exists():
            # The file did not exist at snapshot time but was written by
            # the patcher mid-chain — drop it to honor all-or-nothing
            # semantics.
            dst.unlink()


def _cleanup_snapshots(
    processing_dir: Path,
    *,
    keep_last: int = 5,
    max_age_hours: float = 24.0,
    logger: logging.Logger | None = None,
) -> None:
    """Enforce the T22 lifecycle: keep at most ``keep_last`` snapshots
    per stage AND drop any snapshot older than ``max_age_hours``.

    No-op when the snapshots root does not exist yet. Idempotent.
    """

    root = _snapshots_root(processing_dir)
    if not root.exists():
        return
    entries = sorted(
        (p for p in root.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
    )
    cutoff = time.time() - max_age_hours * 3600
    aged: list[Path] = [p for p in entries if p.stat().st_mtime < cutoff]
    excess: list[Path] = entries[:-keep_last] if len(entries) > keep_last else []
    to_drop = {p.name: p for p in aged + excess}
    for p in to_drop.values():
        try:
            shutil.rmtree(p)
        except OSError as exc:
            if logger:
                logger.warning(
                    "Stage 8b: failed to drop snapshot %s: %r", p.name, exc
                )


def clean_snapshots(processing_dir: Path) -> None:
    """Public entry for ``orchestrator.py --clean`` to drop every Stage
    8b snapshot regardless of age.
    """

    root = _snapshots_root(processing_dir)
    if root.exists():
        shutil.rmtree(root)


# ── Patch Diff renderer (T22) ────────────────────────────────────────────────


def _patch_diff_path(artifact_path: Path) -> Path:
    return artifact_path.parent / f"{artifact_path.stem} Patch Diff.md"


def _render_diff_block(decision: PatchDecision) -> str:
    """Render one fenced ```diff block. Identical old/new segments
    produce a "no-op" placeholder rather than an empty block so the
    operator can tell the difference between "patch was a noop" and "no
    diff was rendered".
    """

    if decision.old_segment == decision.new_segment:
        return (
            "```diff\n"
            "  (no-op: annotation already present at anchor)\n"
            "```\n"
        )
    lines: list[str] = ["```diff"]
    old_lines = decision.old_segment.splitlines() or [""]
    new_lines = decision.new_segment.splitlines() or [""]
    # Common prefix: lines that appear in both old and new are "context"
    # lines. PR-1 is annotation-insertion only, so the common prefix is
    # always the entire old segment and the new segment is "old + inserted
    # annotation lines below". We exploit that to keep the diff readable.
    common_prefix = 0
    while (
        common_prefix < len(old_lines)
        and common_prefix < len(new_lines)
        and old_lines[common_prefix] == new_lines[common_prefix]
    ):
        common_prefix += 1
    for line in old_lines[:common_prefix]:
        lines.append(f"  {line}")
    for line in old_lines[common_prefix:]:
        lines.append(f"- {line}")
    for line in new_lines[common_prefix:]:
        lines.append(f"+ {line}")
    lines.append("```")
    return "\n".join(lines) + "\n"


def _render_status_marker(decision: PatchDecision, *, is_ru: bool) -> str:
    """Map decision status → human-readable label used inside Patch Diff."""

    if decision.status == POST_PATCH_STATUS_SKIPPED:
        return (
            "⏸ skipped (--review-only)" if not is_ru
            else "⏸ пропущен (--review-only)"
        )
    if decision.status == POST_PATCH_STATUS_MARKDOWN_ANNOTATED:
        return (
            "⚠️ markdown_annotated (applied; JSON unchanged)"
            if not is_ru
            else "⚠️ markdown_annotated (применён; JSON не менялся)"
        )
    if decision.status == POST_PATCH_STATUS_PATCH_REJECTED:
        base = "❌ patch_rejected" if not is_ru else "❌ patch_rejected"
        return f"{base} ({decision.reason})" if decision.reason else base
    return decision.status


def render_patch_diff(
    *,
    stage_id: str,
    artifact_path: Path,
    decisions: list[PatchDecision],
    mode: str,
    language: str,
) -> str:
    """Render the Patch Diff markdown artifact.

    Layout:
    - H1 title
    - metadata table (stage, artifact, mode, route summary)
    - one H2 section per route, decisions ordered by severity then
      rule_id (matches Sanity-check Report ordering)
    - per decision: H3 with rule_id + severity, ``**Status:**`` line,
      ``**Source:**`` line, ``**Route:**`` line, optional ``**Reason:**``
      line on rejection, then a fenced ```diff block with the segment.

    Stable across runs — operators diff this file across re-runs to see
    what the patcher changed about its own behavior.
    """

    is_ru = language == "ru"
    title = (
        f"Patch Diff — {artifact_path.name}" if not is_ru
        else f"Diff патчей — {artifact_path.name}"
    )
    lines: list[str] = [f"# {title}", ""]
    lines.append(f"- **Stage:** `{stage_id}`")
    lines.append(f"- **Artifact:** `{artifact_path.name}`")
    lines.append(f"- **Mode:** `{mode}`")
    # Per-route count for quick triage at the top of the file.
    counts_by_route: dict[str, int] = {}
    for d in decisions:
        counts_by_route[d.route] = counts_by_route.get(d.route, 0) + 1
    if counts_by_route:
        summary = ", ".join(
            f"{route}({counts_by_route[route]})"
            for route in PR1_MARKDOWN_ROUTES
            if route in counts_by_route
        )
        lines.append(f"- **Routes considered:** {summary}")
    else:
        lines.append(
            "- **Routes considered:** none (no routable issues)"
            if not is_ru
            else "- **Учтённые маршруты:** нет (нет маршрутизируемых нестыковок)"
        )
    lines.append("")

    if not decisions:
        lines.append(
            "No routable issues — Stage 8b had nothing to patch."
            if not is_ru
            else "Маршрутизируемых нестыковок нет — Stage 8b нечего патчить."
        )
        lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    grouped: dict[str, list[PatchDecision]] = {}
    for d in decisions:
        grouped.setdefault(d.route, []).append(d)
    # Stable per-route ordering: severity then rule_id, mirroring Sanity
    # Report ordering so diff side-by-side review lines up.
    for bucket in grouped.values():
        bucket.sort(
            key=lambda d: (
                SEVERITY_ORDER.get(d.issue.severity, 99),
                d.issue.rule_id,
            )
        )

    status_label = "Status" if not is_ru else "Статус"
    source_label = "Source" if not is_ru else "Источник"
    route_label = "Route" if not is_ru else "Маршрут"
    reason_label = "Reason" if not is_ru else "Причина"

    counter = 0
    for route in PR1_MARKDOWN_ROUTES:
        bucket = grouped.get(route)
        if not bucket:
            continue
        lines.append(f"## {route}")
        lines.append("")
        for decision in bucket:
            counter += 1
            issue = decision.issue
            lines.append(
                f"### {counter}. `{issue.rule_id}` — {issue.severity.upper()}"
            )
            lines.append("")
            lines.append(
                f"**{status_label}:** {_render_status_marker(decision, is_ru=is_ru)}"
            )
            lines.append(f"**{source_label}:** `{issue.source}`")
            lines.append(f"**{route_label}:** `{decision.route}`")
            if decision.reason and decision.status != POST_PATCH_STATUS_PATCH_REJECTED:
                # patch_rejected already carries reason inside the status
                # marker; surface separately only when it's not visible
                # there (e.g. anchor lookup failure on a skipped path).
                lines.append(f"**{reason_label}:** {decision.reason}")
            lines.append("")
            lines.append(_render_diff_block(decision))
    return "\n".join(lines).rstrip() + "\n"


# ── post-patch verification chain (T22 — short variant) ──────────────────────


def _post_patch_verify(
    *,
    stage_id: str,
    artifact_path: Path,
    original_text: str,
    patched_text: str,
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
    rule_packs_dir: Path,
    glossary_path: Path,
    precomputed_issues: Iterable[ConsistencyIssue],
    original_high_count: int,
    call_claude_fn: Callable | None,
) -> tuple[bool, str]:
    """Run the markdown-only verification chain on a patched artifact
    that has NOT yet been written to disk.

    Side effect: the patched text is written to ``artifact_path`` for
    the duration of the check (Stage 8a re-review reads from disk), and
    the caller is responsible for restoring the snapshot on rejection.

    Returns ``(passed, reason)``. On any non-recoverable issue (regex
    lint setup error, citation regression, new high-severity issue
    introduced by the patcher) we return ``(False, reason)`` so the
    outer chain rolls back.
    """

    artifact_path.write_text(patched_text, encoding="utf-8")

    # 1. Citation regression check — pre vs post comparison, NOT an
    # absolute "no issues at all" check. Phase 5 calibration on the
    # OZON prod artifact surfaced the original ABSOLUTE check as a
    # false positive: Stage 3 output frequently leaves footnotes with
    # incomplete metadata (missing markdown filename / page locator),
    # and Stage 8b's annotation insertions don't and shouldn't touch
    # the footnote graph. The patcher's responsibility is "don't make
    # citations WORSE"; it is not the citation linter for upstream
    # Stage 3 data quality. Rolling back on pre-existing issues makes
    # apply-mode effectively unusable on prod artifacts.
    _, pre_citation_issues = validate_citation_artifact(
        original_text, require_footnotes=False, check_sequential_numbering=True
    )
    _, post_citation_issues = validate_citation_artifact(
        patched_text, require_footnotes=False, check_sequential_numbering=True
    )
    new_citation_issues = sorted(
        set(post_citation_issues) - set(pre_citation_issues)
    )
    if new_citation_issues:
        return False, (
            "citation_regression: " + "; ".join(new_citation_issues[:3])
        )

    # 2. Regex lint on the patched markdown — picks up the case where
    # the inserted annotation itself happens to match a forbidden
    # pattern (unlikely but worth catching deterministically).
    try:
        rule_pack, _ = load_rule_pack(stage_id, rule_packs_dir)
    except (FileNotFoundError, ValueError, yaml.YAMLError) as exc:
        return False, f"rule_pack_setup: {exc!r}"
    stripped = strip_warning_banner(patched_text)
    try:
        regex_issues = lint_artifact_with_patterns(
            stage_id, stripped, rule_pack, logger=logger
        )
    except ValueError as exc:
        return False, f"regex_lint_setup: {exc!r}"
    new_regex_high = sum(
        1 for i in regex_issues if i.severity == "high"
    )

    # 3. Stage 8a re-review with the same precomputed_issues. We bypass
    # the cache by writing to disk first (the cache key depends on the
    # patched text). A FRESH high-severity finding (above the original
    # baseline count) is treated as a regression introduced by the
    # patcher and triggers rollback.
    try:
        re_result = review_artifact(
            stage_id,
            artifact_path,
            args=args,
            logger=logger,
            prompts_dir=prompts_dir,
            rule_packs_dir=rule_packs_dir,
            glossary_path=glossary_path,
            processing_dir=args.processing_dir,
            call_claude_fn=call_claude_fn,
        )
    except (FileNotFoundError, ValueError, yaml.YAMLError) as exc:
        return False, f"re_review_setup: {exc!r}"
    if re_result.error:
        return False, f"re_review_failed: {re_result.error}"
    llm_high = re_result.counts.get("high", 0)
    precomputed_high = sum(
        1 for i in precomputed_issues if i.severity == "high"
    )
    # Total high-severity after re-review = precomputed high (unchanged,
    # JSON didn't move) + regex high (recomputed) + LLM high (recomputed).
    new_total_high = precomputed_high + new_regex_high + llm_high
    if new_total_high > original_high_count:
        return False, (
            f"regression: high-severity grew "
            f"{original_high_count} → {new_total_high}"
        )
    return True, ""


# ── orchestrator entry point ─────────────────────────────────────────────────


def run_consistency_patcher(
    *,
    stage_id: str,
    artifact_path: Path,
    review_result: ReviewResult,
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
    rule_packs_dir: Path,
    glossary_path: Path,
    precomputed_issues: Iterable[ConsistencyIssue] = (),
    call_claude_fn: Callable | None = None,
) -> PatchOutcome:
    """Stage 8b entry point.

    Inputs map to Stage 8a's contract — ``review_result`` is the
    ``ReviewResult`` returned by ``run_consistency_review`` (already
    merged across M1 / regex / LLM via ``dedup_issues``).
    ``precomputed_issues`` is the same M1 set that was fed into Stage
    8a; we need it again so the verification chain can preserve the
    baseline severity count when comparing pre/post patch.

    Side effects:
    - writes ``<artifact-stem> Patch Diff.md`` next to the artifact;
    - when ``args.apply_patches`` is true, may snapshot to
      ``args.processing_dir/stage_8b_snapshots/<id>/`` and rewrite the
      artifact + Sanity-check Report in-place.

    Returns a ``PatchOutcome``:

    * ``status="skipped"`` — Stage 8b explicitly disabled (e.g. when
      Stage 8a was skipped upstream, or no issues to consider).
    * ``status="no_routable_issues"`` — issues existed but none matched
      a PR-1 route; Patch Diff is still written for traceability.
    * ``status="review_only"`` — default mode; patches were classified
      but not applied. All routable decisions carry status=``skipped``.
    * ``status="applied"`` — ``--apply-patches`` + verification passed;
      all routable decisions carry status=``markdown_annotated``.
    * ``status="applied_with_rejections"`` — apply chain rolled back;
      all routable decisions carry status=``patch_rejected``. Artifact
      reverted from snapshot.
    """

    if getattr(args, "no_consistency_review", False):
        return PatchOutcome(
            status="skipped",
            skipped=True,
            skip_reason="--no-consistency-review",
        )

    issues = list(review_result.issues)
    decisions: list[PatchDecision] = []
    apply_mode = bool(getattr(args, "apply_patches", False))
    language = getattr(args, "language", "en")

    artifact_text = artifact_path.read_text(encoding="utf-8")
    # Patch construction operates on the banner-stripped view so the
    # quote anchors line up with what Stage 8a saw.
    stripped_text = strip_warning_banner(artifact_text)

    # Build per-issue decisions in dedup order so Sanity Report and Patch
    # Diff stay aligned with the same sequencing.
    for issue in issues:
        route = classify_route(issue)
        if route is None:
            continue
        segments = _build_patch_segments(
            stripped_text, issue=issue, route=route, language=language,
        )
        if segments is None:
            # Anchor lookup failed — surface as a skipped/rejected
            # decision rather than swallow it; the operator should see
            # WHY a routable issue produced no patch.
            decisions.append(
                PatchDecision(
                    issue=issue,
                    route=route,
                    old_segment="",
                    new_segment="",
                    status=POST_PATCH_STATUS_PATCH_REJECTED
                    if apply_mode
                    else POST_PATCH_STATUS_SKIPPED,
                    reason="quote anchor not located",
                )
            )
            continue
        _, old_seg, new_seg, _ = segments
        decisions.append(
            PatchDecision(
                issue=issue,
                route=route,
                old_segment=old_seg,
                new_segment=new_seg,
                # Provisional; updated below depending on mode + verify.
                status=POST_PATCH_STATUS_SKIPPED,
                reason="",
            )
        )

    if not decisions:
        # Nothing to patch. Still emit Patch Diff so the artifact set
        # remains stable across runs.
        diff_text = render_patch_diff(
            stage_id=stage_id,
            artifact_path=artifact_path,
            decisions=[],
            mode="review_only" if not apply_mode else "apply",
            language=language,
        )
        diff_path = _patch_diff_path(artifact_path)
        diff_path.write_text(diff_text, encoding="utf-8")
        return PatchOutcome(
            status="no_routable_issues",
            decisions=[],
            patch_diff_path=diff_path,
        )

    # ── Review-only branch (default per CLI contract) ────────────────────────
    if not apply_mode:
        decisions = [
            replace(d, status=POST_PATCH_STATUS_SKIPPED)
            if d.status != POST_PATCH_STATUS_PATCH_REJECTED
            else d
            for d in decisions
        ]
        diff_text = render_patch_diff(
            stage_id=stage_id,
            artifact_path=artifact_path,
            decisions=decisions,
            mode="review_only",
            language=language,
        )
        diff_path = _patch_diff_path(artifact_path)
        diff_path.write_text(diff_text, encoding="utf-8")
        updated_result = _apply_statuses_to_result(
            review_result, decisions,
        )
        # Re-render Sanity Report with skipped statuses surfaced.
        _rewrite_sanity_report(
            stage_id=stage_id,
            artifact_path=artifact_path,
            result=updated_result,
            language=language,
        )
        return PatchOutcome(
            status="review_only",
            decisions=decisions,
            patch_diff_path=diff_path,
            updated_result=updated_result,
        )

    # ── Apply branch (transactional, markdown-only) ──────────────────────────
    snapshot_dir = _new_snapshot_dir(args.processing_dir)
    sanity_path = _sanity_report_path(artifact_path)
    _save_snapshot(snapshot_dir, artifact_path, sanity_path)
    logger.info(
        "Stage 8b: snapshot for %s at %s",
        stage_id,
        snapshot_dir.name,
    )

    # Apply insertions sequentially against the stripped (banner-less)
    # view. Each insertion sees the result of the prior one so multiple
    # annotations land in their respective anchors without colliding.
    patched_stripped = stripped_text
    applied_decisions: list[PatchDecision] = []
    for decision in decisions:
        if decision.status == POST_PATCH_STATUS_PATCH_REJECTED:
            # Anchor lookup already failed during classification — keep
            # the rejection and skip apply.
            applied_decisions.append(decision)
            continue
        segments = _build_patch_segments(
            patched_stripped,
            issue=decision.issue,
            route=decision.route,
            language=language,
        )
        if segments is None:
            applied_decisions.append(
                replace(
                    decision,
                    status=POST_PATCH_STATUS_PATCH_REJECTED,
                    reason="quote anchor disappeared mid-chain",
                )
            )
            continue
        patched_stripped, old_seg, new_seg, _ = segments
        applied_decisions.append(
            replace(decision, old_segment=old_seg, new_segment=new_seg)
        )

    # Re-attach banner: the banner Stage 8a inserted earlier reflected
    # the pre-patch ReviewResult; we keep it for now so verification
    # sees the same banner context. The final banner refresh happens
    # AFTER successful verification, using the updated_result.
    has_high = review_result.counts.get("high", 0) > 0
    accept_high = getattr(args, "accept_high_severity", False)
    if has_high and not accept_high:
        patched_full = apply_warning_banner(
            patched_stripped, review_result, language
        )
    else:
        patched_full = patched_stripped

    original_high = review_result.counts.get("high", 0)
    # Pre-patch view used by the citation pre/post comparison: same banner
    # context as `patched_full` so the diff isolates patcher-introduced
    # changes rather than banner artefacts.
    if has_high and not accept_high:
        original_full = apply_warning_banner(
            stripped_text, review_result, language
        )
    else:
        original_full = stripped_text
    passed, reason = _post_patch_verify(
        stage_id=stage_id,
        artifact_path=artifact_path,
        original_text=original_full,
        patched_text=patched_full,
        args=args,
        logger=logger,
        prompts_dir=prompts_dir,
        rule_packs_dir=rule_packs_dir,
        glossary_path=glossary_path,
        precomputed_issues=precomputed_issues,
        original_high_count=original_high,
        call_claude_fn=call_claude_fn,
    )
    if not passed:
        logger.warning(
            "Stage 8b: rollback for %s — %s",
            stage_id,
            reason,
        )
        _restore_snapshot(snapshot_dir, artifact_path, sanity_path)
        final_decisions = [
            replace(
                d,
                status=POST_PATCH_STATUS_PATCH_REJECTED,
                reason=d.reason or reason,
            )
            for d in applied_decisions
        ]
        diff_text = render_patch_diff(
            stage_id=stage_id,
            artifact_path=artifact_path,
            decisions=final_decisions,
            mode="apply",
            language=language,
        )
        diff_path = _patch_diff_path(artifact_path)
        diff_path.write_text(diff_text, encoding="utf-8")
        updated_result = _apply_statuses_to_result(
            review_result, final_decisions,
        )
        _rewrite_sanity_report(
            stage_id=stage_id,
            artifact_path=artifact_path,
            result=updated_result,
            language=language,
        )
        _cleanup_snapshots(args.processing_dir, logger=logger)
        return PatchOutcome(
            status="applied_with_rejections",
            decisions=final_decisions,
            patch_diff_path=diff_path,
            updated_result=updated_result,
            snapshot_dir=snapshot_dir,
        )

    final_decisions = [
        replace(d, status=POST_PATCH_STATUS_MARKDOWN_ANNOTATED)
        if d.status == POST_PATCH_STATUS_SKIPPED
        else d
        for d in applied_decisions
    ]
    # Per-decision pre-apply anchor failures don't trigger rollback
    # (T22: rollback fires on validation fail, not on individual anchor
    # misses); but they DO mean some routable issues never got patched.
    # Reflect that in the outer status so the orchestrator and operator
    # don't see "applied" when nothing actually changed (or only a
    # subset did). Anything other than uniform success is reported as
    # ``applied_with_rejections`` — operators read Patch Diff for the
    # per-decision breakdown.
    annotated_count = sum(
        1 for d in final_decisions
        if d.status == POST_PATCH_STATUS_MARKDOWN_ANNOTATED
    )
    rejected_count = sum(
        1 for d in final_decisions
        if d.status == POST_PATCH_STATUS_PATCH_REJECTED
    )
    if annotated_count == 0 and rejected_count > 0:
        outer_status = "applied_with_rejections"
    elif rejected_count > 0:
        outer_status = "applied_with_rejections"
    else:
        outer_status = "applied"
    diff_text = render_patch_diff(
        stage_id=stage_id,
        artifact_path=artifact_path,
        decisions=final_decisions,
        mode="apply",
        language=language,
    )
    diff_path = _patch_diff_path(artifact_path)
    diff_path.write_text(diff_text, encoding="utf-8")
    updated_result = _apply_statuses_to_result(review_result, final_decisions)
    _rewrite_sanity_report(
        stage_id=stage_id,
        artifact_path=artifact_path,
        result=updated_result,
        language=language,
    )
    _cleanup_snapshots(args.processing_dir, logger=logger)
    return PatchOutcome(
        status=outer_status,
        decisions=final_decisions,
        patch_diff_path=diff_path,
        updated_result=updated_result,
        snapshot_dir=snapshot_dir,
    )


# ── helpers shared by both branches ──────────────────────────────────────────


def _apply_statuses_to_result(
    review_result: ReviewResult,
    decisions: Iterable[PatchDecision],
) -> ReviewResult:
    """Return a fresh ``ReviewResult`` whose issues carry the
    ``post_patch_status`` from each matching decision. Issues not
    covered by any decision keep their existing status (typically
    ``None``).
    """

    status_by_key: dict[tuple[str, str, str], str] = {}
    for d in decisions:
        key = (d.issue.rule_id, d.issue.source, d.issue.quote)
        # Encode reason into the status string when the renderer needs
        # it (patch_rejected only — markdown_annotated and skipped are
        # self-describing).
        if d.status == POST_PATCH_STATUS_PATCH_REJECTED and d.reason:
            status_by_key[key] = f"{POST_PATCH_STATUS_PATCH_REJECTED}: {d.reason}"
        else:
            status_by_key[key] = d.status
    new_issues: list[ConsistencyIssue] = []
    for issue in review_result.issues:
        key = (issue.rule_id, issue.source, issue.quote)
        if key in status_by_key:
            new_issues.append(
                replace(issue, post_patch_status=status_by_key[key])
            )
        else:
            new_issues.append(issue)
    return ReviewResult(
        issues=new_issues,
        counts=_count_by_severity(new_issues),
        cache_key=review_result.cache_key,
        cache_hit=review_result.cache_hit,
        error=review_result.error,
        raw_response=review_result.raw_response,
    )


def _rewrite_sanity_report(
    *,
    stage_id: str,
    artifact_path: Path,
    result: ReviewResult,
    language: str,
) -> None:
    """Re-render Sanity-check Report after Stage 8b modifies statuses.
    Writes the file next to ``artifact_path`` (same location Stage 8a
    used).
    """

    text = render_sanity_report(
        stage_id=stage_id,
        artifact_path=artifact_path,
        result=result,
        language=language,
    )
    _sanity_report_path(artifact_path).write_text(text, encoding="utf-8")
