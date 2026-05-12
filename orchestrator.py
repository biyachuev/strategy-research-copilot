#!/usr/bin/env python3
"""
Strategy Research CoPilot 2.0 — Orchestrator

Prompt-driven company strategy research pipeline using Claude CLI.

This standalone v2 project keeps orchestration, resume, and file handling in
Python while delegating stage logic to editable prompt templates.
"""

import argparse
import json
import logging
import shutil
import sys
import time
from pathlib import Path

from core_support import (
    CHUNK_SIZE,
    CLAUDE_TIMEOUT,
    DOWNLOAD_THREADS,
    FUTURE_TIMEOUT,
    HTTP_MAX_BYTES,
    MAX_ARTICLES,
    MAX_CONTEXT_CHARS,
    RESEARCH_THREADS,
    SEARCH_RESULTS_PER_QUERY,
    DIR_IR_RESEARCH,
    DIR_MATERIALS,
    DIR_PEOPLE,
    DIR_PROCESSING,
    _RED,
    _RESET,
    collect_materials,
    _detect_pdf_converter,
    clear_completed_from_stage,
    convert_documents,
    find_convertible_files,
    get_completed_stages,
    save_completed_stage,
    update_run_manifest,
    write_run_args,
    validate_stage_1_output,
    validate_stage_4_profile,
    validate_stage_4_selection,
)
from stages import (
    run_research_substage,
    stage_1_scan_and_queries,
    stage_2_claude_web_search,
    stage_2_ddg_search,
    stage_3_org_structure,
    stage_4_people_profiles,
    stage_5_facts_and_figures,
    stage_6_generate_strategy,
    stage_7_confidence,
)
from stages_review import run_consistency_review
from stages_patch import run_consistency_patcher


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Strategy Research CoPilot 2.0 — company strategy research via "
            "Play to Win using Claude CLI"
        )
    )
    parser.add_argument("company", help="Company or division name")
    parser.add_argument(
        "--workdir",
        type=Path,
        default=None,
        help="Working folder for outputs and local source materials (default: Runs/{company})",
    )
    parser.add_argument(
        "--parent-company",
        default=None,
        help="Parent company name when analyzing a division or business unit",
    )
    parser.add_argument(
        "--skip-search",
        action="store_true",
        help="Skip Stage 2 web research and work only with local/converted materials",
    )
    parser.add_argument(
        "--from-stage",
        type=int,
        default=0,
        help="Resume from analytical stage N (1-6); Stage 0 conversion still runs first",
    )
    parser.add_argument(
        "--max-articles",
        type=int,
        default=MAX_ARTICLES,
        help=f"Maximum number of saved web research articles in DDG mode (default: {MAX_ARTICLES})",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override Claude model for all stages; otherwise quality-mode defaults are used",
    )
    parser.add_argument(
        "--quality",
        choices=["optimal", "high"],
        default="optimal",
        help="Quality mode: optimal (faster, Sonnet-heavy) or high (Opus on key synthesis stages)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=CLAUDE_TIMEOUT,
        help=f"Timeout per Claude call in seconds (default: {CLAUDE_TIMEOUT})",
    )
    parser.add_argument(
        "--context",
        default=None,
        help="Additional scope or exclusions for the analysis",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Delete the _processing directory after a successful run",
    )
    parser.add_argument(
        "--search-engine",
        choices=["claude", "ddg"],
        default=None,
        help="Web research engine: auto by quality (optimal -> ddg, high -> claude), or set explicitly",
    )
    parser.add_argument(
        "--enable-stage-4",
        action="store_true",
        help="Enable Stage 4 executive profiles; disabled by default due to privacy sensitivity",
    )
    parser.add_argument(
        "--auto-delete-profiles",
        action="store_true",
        help="Automatically delete saved Stage 4 executive profile files after the pipeline completes; downstream outputs may still contain personal data",
    )
    parser.add_argument(
        "--language",
        choices=["en", "ru"],
        default="en",
        help="Output document language: en (default) or ru",
    )
    parser.add_argument(
        "--pdf-converter",
        type=Path,
        default=None,
        help="Path to pdf_to_md_claude.py for Stage 0 PDF conversion (auto-detected if omitted)",
    )
    parser.add_argument(
        "--research-dir",
        type=Path,
        default=None,
        help="Path to IR materials directory (default: {workdir}/Materials/IR Research)",
    )
    parser.add_argument(
        "--research-companies",
        nargs="*",
        default=None,
        help="Filter: process only these company subdirectories in --research-dir",
    )
    parser.add_argument(
        "--skip-research",
        action="store_true",
        help="Skip the Research substage (R0-R4); use when IR materials are already in place",
    )
    parser.add_argument(
        "--research-only",
        action="store_true",
        help="Run only the Research substage (R0-R4) without the main analytical pipeline",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable DEBUG logs in the console as well as processing.log",
    )
    parser.add_argument(
        "--max-context-chars",
        type=int,
        default=MAX_CONTEXT_CHARS,
        help=f"Maximum estimated markdown size before two-pass synthesis (default: {MAX_CONTEXT_CHARS})",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=CHUNK_SIZE,
        help=f"Maximum estimated markdown size per chunk in two-pass synthesis (default: {CHUNK_SIZE})",
    )
    parser.add_argument(
        "--research-workers",
        type=int,
        default=RESEARCH_THREADS,
        help=f"Parallel workers for Claude theme research (default: {RESEARCH_THREADS})",
    )
    parser.add_argument(
        "--download-workers",
        type=int,
        default=DOWNLOAD_THREADS,
        help=f"Parallel workers for DDG search and downloads (default: {DOWNLOAD_THREADS})",
    )
    parser.add_argument(
        "--future-timeout",
        type=int,
        default=FUTURE_TIMEOUT,
        help=f"Per-future timeout for parallel search/research tasks in seconds (default: {FUTURE_TIMEOUT})",
    )
    parser.add_argument(
        "--http-max-bytes",
        type=int,
        default=HTTP_MAX_BYTES,
        help=f"Maximum bytes to read from a fetched web page (default: {HTTP_MAX_BYTES})",
    )
    parser.add_argument(
        "--pass1-workers",
        type=int,
        default=3,
        help="Parallel workers for two-pass extraction (Pass 1 chunks) (default: 3)",
    )
    parser.add_argument(
        "--stage4-workers",
        type=int,
        default=2,
        help="Parallel workers for Stage 4 people profiles (default: 2)",
    )
    parser.add_argument(
        "--stage4-min-local-files",
        type=int,
        default=3,
        help="Minimum targeted local files per person before web search is used in Stage 4 (default: 3)",
    )
    parser.add_argument(
        "--r0-claude-timeout",
        type=int,
        default=120,
        help="Timeout in seconds for Claude fallback in R0 IR discovery (default: 120)",
    )
    parser.add_argument(
        "--ir-domain",
        type=str,
        default=None,
        help="Override R0 discovery: search this domain for IR documents",
    )
    parser.add_argument(
        "--ir-url",
        type=str,
        default=None,
        help="Override R0 discovery: parse this URL as an IR page to extract PDF links",
    )
    parser.add_argument(
        "--ir-pdf-url",
        type=str,
        default=None,
        help="Override R0 discovery: directly download this PDF URL",
    )

    # ── Stage 8a — Internal Consistency Review (Phase 2) ───────────────────
    parser.add_argument(
        "--no-consistency-review",
        action="store_true",
        help="Disable Stage 8a cleanroom consistency review entirely (faster drafts)",
    )
    parser.add_argument(
        "--strict-consistency",
        action="store_true",
        help=(
            "Stage 8a: any high-severity issue fails the stage and aborts the run. "
            "Use for production / CI runs."
        ),
    )
    parser.add_argument(
        "--accept-high-severity",
        action="store_true",
        help=(
            "Stage 8a: accept high-severity issues without inserting the warning banner. "
            "Issues are still recorded in the Sanity-check Report."
        ),
    )
    parser.add_argument(
        "--review-stage-5",
        action="store_true",
        help=(
            "Stage 8a: also review the Facts and Figures artifact (Stage 5). "
            "Disabled by default — Phase 2 prioritizes Stage 3 and Stage 6."
        ),
    )

    # ── Stage 8b — Internal Consistency Auto-Patch (Phase 5 PR-1) ──────────
    parser.add_argument(
        "--apply-patches",
        action="store_true",
        help=(
            "Stage 8b: apply markdown-annotation patches transactionally "
            "(snapshot + verification + rollback on regression). Default is "
            "review-only — Stage 8b emits a Patch Diff artifact but does "
            "NOT modify the original markdown."
        ),
    )

    args = parser.parse_args()
    for field in (
        "timeout",
        "max_articles",
        "max_context_chars",
        "chunk_size",
        "research_workers",
        "download_workers",
        "future_timeout",
        "http_max_bytes",
    ):
        if getattr(args, field) <= 0:
            parser.error(f"--{field.replace('_', '-')} must be > 0")

    if args.strict_consistency and args.accept_high_severity:
        parser.error(
            "--strict-consistency and --accept-high-severity are mutually exclusive"
        )
    _user_chose_search = args.search_engine is not None
    if args.search_engine is None:
        args.search_engine = "claude" if args.quality == "high" else "ddg"
    # Flag for later warning when user explicitly pairs optimal+claude.
    args._warn_optimal_claude = (
        _user_chose_search
        and args.quality == "optimal"
        and args.search_engine == "claude"
    )

    # Default workdir: Runs/{company}/ relative to project root
    script_dir = Path(__file__).parent
    if args.workdir is None:
        args.workdir = script_dir / "Runs" / args.company
    else:
        args.workdir = args.workdir.resolve()
    args.processing_dir = args.workdir / DIR_PROCESSING
    args.search_results_per_query = SEARCH_RESULTS_PER_QUERY
    if args.pdf_converter is None:
        args.pdf_converter = _detect_pdf_converter()
    else:
        args.pdf_converter = args.pdf_converter.resolve()

    # Default research_dir: inside the working directory
    if args.research_dir is None:
        args.research_dir = args.workdir / DIR_MATERIALS / DIR_IR_RESEARCH
    else:
        args.research_dir = args.research_dir.resolve()
    return args


# ── Stage 8a helper ───────────────────────────────────────────────────────────


def _run_stage_8a_review(
    *,
    stage_id: str,
    stage_number: int,
    artifact_path: Path,
    args: argparse.Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
    rule_packs_dir: Path,
    glossary_path: Path,
    precomputed_issues=(),
) -> None:
    """Run Stage 8a after a successful generation stage.

    Aborts the run with sys.exit(1) when the review reports `failed` status:
      - --strict-consistency and a high-severity issue was found, OR
      - the cleanroom reviewer call itself failed (network/timeout).

    `completed_with_warnings` is logged but not fatal — the artifact carries
    a warning banner and the Sanity-check Report sits next to it.

    ``precomputed_issues`` (Phase 4): typed ConsistencyIssue values from a
    pre-stage deterministic actuator (e.g. Stage 3's M1 validator). Passed
    through unmodified to ``run_consistency_review``.
    """

    outcome = run_consistency_review(
        stage_id=stage_id,
        artifact_path=artifact_path,
        args=args,
        logger=logger,
        prompts_dir=prompts_dir,
        rule_packs_dir=rule_packs_dir,
        glossary_path=glossary_path,
        precomputed_issues=precomputed_issues,
    )
    if outcome.skipped:
        return
    if outcome.status == "failed":
        logger.error(
            "Stage %d consistency review failed (Stage 8a) — aborting run.",
            stage_number,
        )
        sys.exit(1)
    if outcome.status == "completed_with_warnings":
        logger.warning(
            "Stage %d completed with warnings — see %s for details.",
            stage_number,
            outcome.report_path.name if outcome.report_path else "Sanity-check Report",
        )

    # Phase 5 PR-1: Stage 8b auto-patcher (annotation-first, markdown-only).
    # Runs after every successful Stage 8a so the Patch Diff artifact
    # sits next to the Sanity-check Report. Default is review-only —
    # the artifact is left untouched unless --apply-patches is set.
    if outcome.result is not None:
        patch_outcome = run_consistency_patcher(
            stage_id=stage_id,
            artifact_path=artifact_path,
            review_result=outcome.result,
            args=args,
            logger=logger,
            prompts_dir=prompts_dir,
            rule_packs_dir=rule_packs_dir,
            glossary_path=glossary_path,
            precomputed_issues=precomputed_issues,
        )
        if patch_outcome.status == "applied":
            logger.info(
                "Stage %d Stage 8b: %d patch(es) applied — see %s.",
                stage_number,
                len(patch_outcome.decisions),
                patch_outcome.patch_diff_path.name
                if patch_outcome.patch_diff_path else "Patch Diff.md",
            )
        elif patch_outcome.status == "applied_with_rejections":
            logger.warning(
                "Stage %d Stage 8b: patch chain rolled back — see %s.",
                stage_number,
                patch_outcome.patch_diff_path.name
                if patch_outcome.patch_diff_path else "Patch Diff.md",
            )
        elif patch_outcome.status == "review_only" and patch_outcome.decisions:
            logger.info(
                "Stage %d Stage 8b (review-only): %d routable patch(es) — "
                "see %s; pass --apply-patches to apply.",
                stage_number,
                len(patch_outcome.decisions),
                patch_outcome.patch_diff_path.name
                if patch_outcome.patch_diff_path else "Patch Diff.md",
            )


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()

    # Setup logging
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("strategy_copilot2")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    logger.propagate = False
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.DEBUG if args.debug else logging.INFO)

    class _ConsoleFormatter(logging.Formatter):
        """Show level prefix only for WARNING and above; INFO lines get no tag."""
        def format(self, record: logging.LogRecord) -> str:
            ts = self.formatTime(record, self.datefmt)
            if record.levelno >= logging.WARNING:
                return f"[{ts}] {record.levelname}: {record.getMessage()}"
            return f"[{ts}] {record.getMessage()}"

    ch.setFormatter(_ConsoleFormatter(datefmt="%y-%m-%d %H:%M"))
    logger.addHandler(ch)
    if not args.clean:
        log_file = args.processing_dir / "processing.log"
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s: %(message)s", datefmt="%y-%m-%d %H:%M"))
        logger.addHandler(fh)

    # Print banner
    print(f"\n{_RED}REPORT LANGUAGE: {args.language.upper()}{_RESET}\n")

    logger.info("=" * 60)
    logger.info("Strategy Research CoPilot 2.0 (Orchestrator)")
    logger.info(f"Company:      {args.company}")
    if args.parent_company:
        logger.info(f"Parent:       {args.parent_company}")
    logger.info(f"Working dir:  {args.workdir}")
    logger.info(f"Quality:      {args.quality}")
    logger.info(f"Search:       {'off' if args.skip_search else args.search_engine}")
    logger.info(f"PDF convert:  {args.pdf_converter if args.pdf_converter else 'off/auto-not-found'}")
    logger.info(f"Stage 4:      {'enabled' if args.enable_stage_4 else 'disabled'}")
    logger.info(f"Research dir: {args.research_dir}")
    if args.research_companies:
        logger.info(f"Research cos: {', '.join(args.research_companies)}")
    if args.skip_research:
        logger.info("Research:     skipped (IR materials provided manually)")
    if args.research_only:
        logger.info("Mode:         research-only")
    logger.info(f"Language:     {args.language}")
    if getattr(args, "_warn_optimal_claude", False):
        logger.warning(
            "NOTE: quality=optimal + search=claude is non-standard. "
            "Claude WebSearch saves raw Originals that inflate the analytical corpus. "
            "Consider using --search-engine ddg (default for optimal) for faster runs."
        )
    logger.info("=" * 60)

    # Persist resolved invocation for reproducibility (captures --context and every
    # other CLI flag, which the banner above does not log in full).
    try:
        write_run_args(args, args.processing_dir)
    except OSError as e:
        logger.warning(f"Could not write run_args.json: {e}")

    # Find prompts directory
    script_dir = Path(__file__).parent
    prompts_dir = script_dir / "prompts"
    if not prompts_dir.exists():
        logger.error(f"Prompts directory not found: {prompts_dir}")
        sys.exit(1)
    rule_packs_dir = script_dir / "rule_packs"
    glossary_path = prompts_dir / "_glossary_authorities.md"

    from_stage = args.from_stage
    if from_stage > 0:
        # --from-stage N must force rerun of stage N and later, even if a previous run
        # already marked them completed. Drop those markers before reading them back.
        clear_completed_from_stage(from_stage, args.processing_dir)
    completed = get_completed_stages(args.processing_dir)
    t_total = time.time()

    # Stage 0 / pre-stage
    convert_documents(args, logger)

    # Research substage (R0–R4)
    args.research_dir.mkdir(parents=True, exist_ok=True)
    if args.skip_research:
        logger.info("Skipping Research substage (--skip-research)")
    else:
        run_research_substage(args, logger, prompts_dir)
    if args.research_only:
        elapsed = time.time() - t_total
        logger.info("=" * 60)
        logger.info(f"Research-only mode done. Total time: {elapsed / 60:.1f} min")
        logger.info("=" * 60)
        return

    # Stage 1
    queries: list[str] | None = [] if args.skip_search else None
    if from_stage <= 1 and 1 not in completed:
        queries = stage_1_scan_and_queries(args, logger, prompts_dir)
        if queries is not None:
            save_completed_stage(1, args.processing_dir)
            update_run_manifest(1, args, args.processing_dir)
        else:
            logger.error("Stage 1 failed")
            sys.exit(1)
    elif not args.skip_search:
        queries_path = args.processing_dir / "stage_1_queries.json"
        if queries_path.exists():
            loaded = json.loads(queries_path.read_text(encoding="utf-8"))
            queries = [q for q in loaded if isinstance(q, str)] if isinstance(loaded, list) else None
            logger.info(f"Stage 1 skipped, loaded {len(queries) if queries else 0} queries")
        else:
            logger.warning("Stage 1 is marked complete but stage_1_queries.json is missing")

    # Stage 2
    if from_stage <= 2 and 2 not in completed:
        if not args.skip_search and not queries:
            logger.warning("Stage 2 requires Stage 1 queries; rerunning Stage 1")
            queries = stage_1_scan_and_queries(args, logger, prompts_dir)
            if queries is not None:
                save_completed_stage(1, args.processing_dir)
            else:
                logger.error("Stage 1 rerun failed")
                sys.exit(1)
        if args.search_engine == "claude":
            result = stage_2_claude_web_search(queries, args, logger, prompts_dir)
        else:
            result = stage_2_ddg_search(queries, args, logger, prompts_dir)
        if result is not None:
            save_completed_stage(2, args.processing_dir)
            update_run_manifest(2, args, args.processing_dir)
        else:
            logger.error("Stage 2 failed")
            sys.exit(1)
    else:
        logger.info("Stage 2 skipped")

    # Stage 3 — Phase 4: returns (artifact_path, M1ValidationOutcome) on
    # success. M1 findings (NUMERIC / ENTITY / METHODOLOGY) are surfaced
    # to Stage 8a as precomputed_issues so they appear in the unified
    # Sanity-check Report with source="m1_validator". Legacy test mocks
    # may still return just a Path; treat that as "no M1 findings".
    if from_stage <= 3 and 3 not in completed:
        stage_3_result = stage_3_org_structure(args, logger, prompts_dir)
        if stage_3_result:
            from stages_m1 import m1_findings_to_issues
            if isinstance(stage_3_result, tuple):
                artifact_path, m1_outcome = stage_3_result
                precomputed = m1_findings_to_issues(m1_outcome) if m1_outcome else []
            else:
                artifact_path = stage_3_result
                precomputed = []
            _run_stage_8a_review(
                stage_id="stage_3",
                stage_number=3,
                artifact_path=artifact_path,
                args=args,
                logger=logger,
                prompts_dir=prompts_dir,
                rule_packs_dir=rule_packs_dir,
                glossary_path=glossary_path,
                precomputed_issues=precomputed,
            )
            save_completed_stage(3, args.processing_dir)
            update_run_manifest(3, args, args.processing_dir)
        else:
            logger.error("Stage 3 failed")
            sys.exit(1)
    else:
        logger.info("Stage 3 skipped")

    # Stage 4
    if not args.enable_stage_4:
        logger.info("Stage 4 skipped (use --enable-stage-4 to enable)")
    elif from_stage <= 4 and 4 not in completed:
        result = stage_4_people_profiles(args, logger, prompts_dir)
        if result is not None:
            save_completed_stage(4, args.processing_dir)
            update_run_manifest(4, args, args.processing_dir)
        else:
            # Stage 4 is opt-in via --enable-stage-4 and produces nice-to-have
            # executive profiles, not core strategy artifacts. Its failure must
            # not abort the pipeline; Stage 5/6 still produce the final Strategy.
            # Do not mark Stage 4 complete so a subsequent run can retry profiles.
            logger.warning(
                "Stage 4 failed — profiles not generated; continuing to Stage 5 "
                "(Stage 4 is optional). Re-run with --enable-stage-4 to retry profiles."
            )
    else:
        logger.info("Stage 4 skipped")

    # Stage 5
    if from_stage <= 5 and 5 not in completed:
        result = stage_5_facts_and_figures(args, logger, prompts_dir)
        if result:
            # Stage 5 review is wired but disabled by default in Phase 2;
            # opt-in via --review-stage-5 once Stage 5 rule pack is fleshed out.
            if getattr(args, "review_stage_5", False):
                _run_stage_8a_review(
                    stage_id="stage_5",
                    stage_number=5,
                    artifact_path=result,
                    args=args,
                    logger=logger,
                    prompts_dir=prompts_dir,
                    rule_packs_dir=rule_packs_dir,
                    glossary_path=glossary_path,
                )
            save_completed_stage(5, args.processing_dir)
            update_run_manifest(5, args, args.processing_dir)
        else:
            logger.error("Stage 5 failed")
            sys.exit(1)
    else:
        logger.info("Stage 5 skipped")

    # Stage 6
    if from_stage <= 6 and 6 not in completed:
        result = stage_6_generate_strategy(args, logger, prompts_dir)
        if result:
            _run_stage_8a_review(
                stage_id="stage_6",
                stage_number=6,
                artifact_path=result,
                args=args,
                logger=logger,
                prompts_dir=prompts_dir,
                rule_packs_dir=rule_packs_dir,
                glossary_path=glossary_path,
            )
            save_completed_stage(6, args.processing_dir)
            update_run_manifest(6, args, args.processing_dir)
        else:
            logger.error("Stage 6 failed")
            sys.exit(1)
    else:
        logger.info("Stage 6 skipped")

    # Stage 7: Confidence scoring (deterministic, no Claude calls)
    stage_7_confidence(args, logger)

    # Cleanup: auto-delete Stage 4 profiles if requested (privacy retention control)
    if args.auto_delete_profiles:
        people_dir = args.workdir / DIR_MATERIALS / DIR_PEOPLE
        if people_dir.exists():
            shutil.rmtree(people_dir)
            logger.info(f"Stage 4 profiles deleted (--auto-delete-profiles): {people_dir}")

    # Cleanup: intermediate files
    if args.clean and args.processing_dir.exists():
        shutil.rmtree(args.processing_dir)
        logger.info(f"Intermediate files deleted: {args.processing_dir}")

    elapsed = time.time() - t_total
    logger.info("=" * 60)
    logger.info(f"Done! Total time: {elapsed / 60:.1f} min")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
