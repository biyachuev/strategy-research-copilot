#!/usr/bin/env python3
"""Phase 5 (Stage 8b) calibration harness — review-only mode.

Re-invokes Stage 8a + Stage 8b (``run_consistency_patcher``,
review-only) on an existing run directory. Stage 8a is cache-driven:
if the artifact text + rule pack + glossary + review prompt haven't
changed since the last review, the cached result is reused and the
LLM is NOT called. With a primed cache the harness is free to run.

Usage:
    python scripts/phase5_calibrate.py Runs/<workdir> --stage stage_3
    python scripts/phase5_calibrate.py Runs/<workdir> --stage stage_6
    python scripts/phase5_calibrate.py Runs/<workdir> --stage stage_3 --json

Side effects (review-only — the markdown artifact is NOT mutated):
* writes ``<artifact-stem> Patch Diff.md`` next to the artifact;
* refreshes ``<artifact-stem> Sanity-check Report.md`` with the
  per-issue ``post_patch_status`` Stage 8b assigned.

Stage 6 requires a prior Stage 8a cache entry (e.g. from a completed
orchestrator run) — without it the script will make a fresh LLM call
and may hit ``timeout`` for long Strategy artifacts. Stage 3 cache is
typically present after any Phase 4+ run.

This harness lives in ``scripts/`` rather than ``orchestrator.py``
because the production orchestrator already invokes
``run_consistency_patcher`` after Stage 8a per stage; the harness is
for one-off re-runs against archived workdirs (Phase 4 calib copies,
historical runs) where you want the Patch Diff without re-generating
upstream stages.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from argparse import Namespace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import stages_m1  # noqa: E402
import stages_review  # noqa: E402
from stages_review import run_consistency_review  # noqa: E402
from stages_patch import run_consistency_patcher  # noqa: E402

PROMPTS_DIR = PROJECT_ROOT / "prompts"
RULE_PACKS_DIR = PROJECT_ROOT / "rule_packs"
GLOSSARY_PATH = PROMPTS_DIR / "_glossary_authorities.md"

_STAGE_TO_ARTIFACT_PATTERN: dict[str, list[str]] = {
    "stage_3": ["Org Structure (Hypothesis) *.md"],
    "stage_6": ["Strategy (Hypothesis) *.md"],
}


def _logger() -> logging.Logger:
    log = logging.getLogger("phase5_calibrate")
    log.handlers.clear()
    log.setLevel(logging.INFO)
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    log.addHandler(h)
    log.propagate = False
    return log


def _find_artifact(workdir: Path, stage_id: str) -> Path:
    patterns = _STAGE_TO_ARTIFACT_PATTERN.get(stage_id, [])
    for pattern in patterns:
        matches = [
            p for p in workdir.glob(pattern)
            if "Sanity-check Report" not in p.name
            and "Patch Diff" not in p.name
        ]
        if matches:
            return matches[0]
    raise FileNotFoundError(
        f"No artifact for {stage_id} under {workdir}"
    )


def _reconstruct_m1_issues(workdir: Path, stage_id: str, logger: logging.Logger):
    """Stage 3 needs M1 precomputed_issues — recover by re-running the
    M1 validator on the persisted 3a payload. Other stages return [].
    """

    if stage_id != "stage_3":
        return []
    payload_path = workdir / "_processing" / "stage_3_payload.json"
    if not payload_path.exists():
        logger.warning("stage_3_payload.json missing — proceeding with empty M1 set")
        return []
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    schema_res = stages_m1.parse_and_validate_schema(payload, logger=logger)
    if not schema_res.ok:
        logger.warning("stage_3_payload.json fails schema — skipping M1 reconstruction")
        return []
    rule_pack, _ = stages_review.load_rule_pack("stage_3", RULE_PACKS_DIR)
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=rule_pack, logger=logger
    )
    return stages_m1.m1_findings_to_issues(outcome)


def _build_args(
    workdir: Path,
    *,
    apply_patches: bool = False,
    timeout: int = 300,
) -> Namespace:
    return Namespace(
        workdir=workdir,
        processing_dir=workdir / "_processing",
        language="ru",
        quality="optimal",
        model=None,
        # Default 300s — Strategy artifacts (Stage 6, 350-650 lines)
        # plus the stage_6 rule pack make Stage 8a re-review reliably
        # exceed the orchestrator default 120s. Override via --timeout.
        timeout=timeout,
        no_consistency_review=False,
        strict_consistency=False,
        accept_high_severity=False,
        review_stage_5=False,
        apply_patches=apply_patches,
        debug=False,
    )


def calibrate(
    workdir: Path,
    stage_id: str,
    logger: logging.Logger,
    *,
    apply_patches: bool = False,
    timeout: int = 300,
) -> dict:
    artifact = _find_artifact(workdir, stage_id)
    logger.info(
        "→ %s :: %s :: artifact=%s :: mode=%s",
        workdir.name, stage_id, artifact.name,
        "apply" if apply_patches else "review_only",
    )
    args = _build_args(workdir, apply_patches=apply_patches, timeout=timeout)
    precomputed = _reconstruct_m1_issues(workdir, stage_id, logger)
    logger.info("  M1 precomputed: %d issue(s)", len(precomputed))

    outcome = run_consistency_review(
        stage_id=stage_id,
        artifact_path=artifact,
        args=args,
        logger=logger,
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        precomputed_issues=precomputed,
    )
    if outcome.skipped or outcome.result is None:
        logger.warning("  Stage 8a skipped or empty — no patcher invocation")
        return {
            "workdir": workdir.name,
            "stage_id": stage_id,
            "review_status": outcome.status,
            "patcher_status": "skipped",
            "decisions": [],
        }
    logger.info(
        "  Stage 8a: %d issue(s) (h=%d m=%d l=%d) cache_hit=%s",
        len(outcome.result.issues),
        outcome.result.counts.get("high", 0),
        outcome.result.counts.get("medium", 0),
        outcome.result.counts.get("low", 0),
        outcome.result.cache_hit,
    )

    patch_outcome = run_consistency_patcher(
        stage_id=stage_id,
        artifact_path=artifact,
        review_result=outcome.result,
        args=args,
        logger=logger,
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        precomputed_issues=precomputed,
    )
    logger.info(
        "  Stage 8b: status=%s decisions=%d patch_diff=%s",
        patch_outcome.status,
        len(patch_outcome.decisions),
        patch_outcome.patch_diff_path.name if patch_outcome.patch_diff_path else "<none>",
    )
    decisions_summary = [
        {
            "rule_id": d.issue.rule_id,
            "severity": d.issue.severity,
            "source": d.issue.source,
            "route": d.route,
            "status": d.status,
            "reason": d.reason,
        }
        for d in patch_outcome.decisions
    ]
    return {
        "workdir": workdir.name,
        "stage_id": stage_id,
        "review_status": outcome.status,
        "patcher_status": patch_outcome.status,
        "decisions": decisions_summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workdir", type=Path, help="Run directory under Runs/")
    parser.add_argument(
        "--stage",
        choices=sorted(_STAGE_TO_ARTIFACT_PATTERN.keys()),
        required=True,
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Emit a JSON summary line at the end (machine-readable)",
    )
    parser.add_argument(
        "--apply-patches", action="store_true",
        help=(
            "Run Stage 8b in apply mode (transactional markdown insertion + "
            "snapshot + Stage 8a re-review LLM call + rollback on regression). "
            "Default is review-only — artifact is not mutated."
        ),
    )
    parser.add_argument(
        "--timeout", type=int, default=300,
        help="Per-LLM-call timeout in seconds (default 300; raise for very "
             "large Stage 6 artifacts).",
    )
    args = parser.parse_args()
    log = _logger()
    summary = calibrate(
        args.workdir.resolve(),
        args.stage,
        log,
        apply_patches=args.apply_patches,
        timeout=args.timeout,
    )
    if args.json:
        print("SUMMARY_JSON " + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
