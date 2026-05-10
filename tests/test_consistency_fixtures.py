"""Sanity-checks and Phase-2 regression tests for the consistency-guard suite.

Phase 1 introduced the fixtures, glossary, and rule-pack skeletons. Phase 2
adds Stage 8a (`review_artifact`); the tests below exercise that with a
mocked Claude (no real LLM calls) so the regression suite stays
deterministic and offline-safe.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "consistency"
RULE_PACKS_DIR = PROJECT_ROOT / "rule_packs"
GLOSSARY_PATH = PROJECT_ROOT / "prompts" / "_glossary_authorities.md"
PROMPTS_DIR = PROJECT_ROOT / "prompts"

EXPECTED_CASES = {
    "authority_license_revocation",
    "shareholders_sum_over_100",
    "entity_catalytic_invest_finance",
    "unknown_with_specifics",
    "circles_double_count",
}

ALLOWED_STAGES = {"stage_3", "stage_5", "stage_6"}
ALLOWED_SEVERITIES = {"high", "medium", "low"}
ALLOWED_FAMILIES = {
    "AUTHORITY",
    "ENTITY",
    "NUMERIC",
    "UNKNOWN_SPECIFICITY",
    "METHODOLOGY",
    "CITATION",
}


def _expected_paths() -> list[Path]:
    return sorted(FIXTURES_DIR.glob("*.expected.json"))


def test_fixture_directory_exists():
    assert FIXTURES_DIR.is_dir(), f"missing fixture dir: {FIXTURES_DIR}"


def test_all_documented_cases_present():
    found = {p.stem.removesuffix(".expected") for p in _expected_paths()}
    assert found == EXPECTED_CASES, (
        f"fixture set drift: missing={EXPECTED_CASES - found}, "
        f"extra={found - EXPECTED_CASES}"
    )


def test_each_case_has_paired_markdown_and_expected():
    """Парность: для каждого .expected.json должен быть одноимённый .md
    (forward), и для каждого .md (кроме README.md) — одноимённый
    .expected.json (reverse). Reverse-направление ловит «забытые»
    expected-файлы при добавлении новой фикстуры.
    """
    expected_cases = {p.stem.removesuffix(".expected") for p in _expected_paths()}

    for case in expected_cases:
        md_path = FIXTURES_DIR / f"{case}.md"
        assert md_path.exists(), f"missing markdown for fixture {case}"
        assert md_path.read_text(encoding="utf-8").strip(), (
            f"fixture {case}.md is empty"
        )

    md_cases = {
        p.stem
        for p in FIXTURES_DIR.glob("*.md")
        if p.name != "README.md"
    }
    orphan_md = md_cases - expected_cases
    assert not orphan_md, (
        f"markdown fixtures without paired .expected.json: {sorted(orphan_md)}"
    )


@pytest.mark.parametrize("expected_path", _expected_paths(), ids=lambda p: p.name)
def test_expected_json_schema(expected_path: Path):
    payload = json.loads(expected_path.read_text(encoding="utf-8"))

    assert isinstance(payload, dict), "expected.json must be an object"
    assert payload.get("stage") in ALLOWED_STAGES, (
        f"unknown stage in {expected_path.name}: {payload.get('stage')!r}"
    )
    assert isinstance(payload.get("case_description"), str)
    assert payload["case_description"].strip(), "case_description is empty"

    issues = payload.get("expected_issues")
    assert isinstance(issues, list) and issues, (
        "expected_issues must be a non-empty list"
    )
    for idx, issue in enumerate(issues):
        assert isinstance(issue, dict), f"issue #{idx} is not an object"
        # rule_id is optional in Phase 1; rule_family is required
        family = issue.get("rule_family")
        assert family in ALLOWED_FAMILIES, (
            f"issue #{idx} has invalid rule_family: {family!r}"
        )
        rule_id = issue.get("rule_id")
        if rule_id is not None:
            assert isinstance(rule_id, str) and rule_id.startswith(family + "_"), (
                f"rule_id {rule_id!r} must start with family prefix {family}_"
            )
        assert issue.get("severity") in ALLOWED_SEVERITIES, (
            f"issue #{idx} has invalid severity: {issue.get('severity')!r}"
        )
        summary = issue.get("summary")
        assert isinstance(summary, str) and summary.strip(), (
            f"issue #{idx} has empty summary"
        )


def test_glossary_present_and_nonempty():
    """M6 артефакт — переиспользуется промптами и Stage 8a."""
    assert GLOSSARY_PATH.exists(), f"missing glossary: {GLOSSARY_PATH}"
    content = GLOSSARY_PATH.read_text(encoding="utf-8").lower()
    # Минимальные опорные точки — не должны исчезнуть при правках.
    for marker in ("банк россии", "акционер", "отзывать", "лицензи"):
        assert marker in content, f"glossary lost reference to {marker!r}"


def test_rule_packs_present():
    """Phase 1 каркас: по одному файлу на stage_3/5/6 + _meta."""
    expected = {"stage_3.yaml", "stage_5.yaml", "stage_6.yaml", "_meta.yaml"}
    actual = {p.name for p in RULE_PACKS_DIR.glob("*.yaml")}
    assert expected.issubset(actual), (
        f"rule_packs missing: {expected - actual}"
    )


def test_rule_packs_parse_when_yaml_available():
    """Если PyYAML доступен — каждый stage-pack должен парситься и иметь
    стабильную структуру. Если нет — тест skip, чтобы Phase 1 не вводил
    жёсткую зависимость в проект.
    """
    yaml = pytest.importorskip("yaml")

    for stage in ("stage_3", "stage_5", "stage_6"):
        pack_path = RULE_PACKS_DIR / f"{stage}.yaml"
        data = yaml.safe_load(pack_path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{pack_path.name}: top-level must be a mapping"
        assert data.get("stage") == stage, (
            f"{pack_path.name}: stage field mismatch ({data.get('stage')!r})"
        )
        rules = data.get("rules")
        assert isinstance(rules, list) and rules, (
            f"{pack_path.name}: rules must be a non-empty list"
        )
        seen_ids: set[str] = set()
        for rule in rules:
            assert isinstance(rule, dict)
            rule_id = rule.get("id")
            assert isinstance(rule_id, str) and rule_id, (
                f"{pack_path.name}: rule has no id"
            )
            family = next(
                (f for f in ALLOWED_FAMILIES if rule_id.startswith(f + "_")),
                None,
            )
            assert family is not None, (
                f"{pack_path.name}: rule {rule_id} has unknown family"
            )
            assert rule_id not in seen_ids, (
                f"{pack_path.name}: duplicate rule id {rule_id}"
            )
            seen_ids.add(rule_id)
            assert rule.get("severity") in ALLOWED_SEVERITIES, (
                f"{pack_path.name}: rule {rule_id} has invalid severity"
            )
            assert isinstance(rule.get("description"), str)
            assert isinstance(rule.get("rationale"), str)
            assert isinstance(rule.get("requires_source_check"), bool), (
                f"{pack_path.name}: rule {rule_id} requires_source_check must be bool"
            )


# ── Phase 2 — Stage 8a (review_artifact) regression tests ─────────────────────

# These tests exercise the cleanroom reviewer with a mocked Claude. They
# assert the contract between review_artifact() and the orchestrator, NOT
# the real LLM's accuracy.

import argparse
import logging

# Phase 2 hard-deps; both tests and the production module require PyYAML.
yaml = pytest.importorskip("yaml")

import stages_review  # noqa: E402


def _mock_claude_response(issues: list[dict]) -> str:
    """Render a canned LLM response in the format the Stage 8a prompt expects:
    a single ```json fenced JSON array.
    """

    body = json.dumps(issues, ensure_ascii=False, indent=2)
    return f"```json\n{body}\n```"


def _make_review_args(workdir: Path, *, language: str = "ru") -> argparse.Namespace:
    """Lightweight Namespace for review_artifact / run_consistency_review.

    Matches the orchestrator's resolved argparse shape closely enough for
    these tests; the production conftest.make_args fixture is heavier than
    needed here.
    """

    return argparse.Namespace(
        workdir=workdir,
        processing_dir=workdir / "_processing",
        language=language,
        quality="optimal",
        model=None,
        timeout=60,
        no_consistency_review=False,
        strict_consistency=False,
        accept_high_severity=False,
        review_stage_5=False,
    )


def _silent_review_logger() -> logging.Logger:
    log = logging.getLogger("test_stages_review")
    log.handlers = []
    log.addHandler(logging.NullHandler())
    log.setLevel(logging.CRITICAL)
    return log


def _expected_for(case: str) -> dict:
    payload = json.loads(
        (FIXTURES_DIR / f"{case}.expected.json").read_text(encoding="utf-8")
    )
    return payload


def _issues_for_mock(expected: dict) -> list[dict]:
    """Convert the .expected.json shape into the Stage 8a output shape.

    The fixtures were authored with `summary` (Phase 1 schema). The Stage 8a
    contract uses `issue` + `suggested_fix`. We map across so the mocked
    Claude returns realistic data.
    """

    out: list[dict] = []
    for raw in expected.get("expected_issues", []):
        out.append(
            {
                "rule_id": raw["rule_id"],
                "severity": raw["severity"],
                "quote": raw["quote"],
                "issue": raw["summary"],
                "suggested_fix": "(test stub) fix per glossary",
            }
        )
    return out


REVIEW_FIXTURE_CASES: list[tuple[str, str]] = [
    ("authority_license_revocation", "stage_6"),
    # Phase 4 / T3: NUMERIC_001 is no longer LLM-active on stage_3 — M1
    # validator closes it deterministically via precomputed_issues. The
    # shareholders_sum_over_100 fixture is covered by the M1 test suite
    # (see Phase 4.1 tests), not by Stage 8a parametrisation.
    ("entity_catalytic_invest_finance", "stage_3"),
    ("unknown_with_specifics", "stage_3"),
    ("circles_double_count", "stage_3"),
]


@pytest.mark.parametrize("case,stage_id", REVIEW_FIXTURE_CASES, ids=lambda v: str(v))
def test_review_artifact_returns_expected_issues(
    tmp_path: Path, case: str, stage_id: str
) -> None:
    """review_artifact passes through Claude-issued issues, validates quotes,
    and counts severities correctly for each Phase-1 fixture.
    """

    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    expected = _expected_for(case)
    mocked_issues = _issues_for_mock(expected)

    calls: list[dict] = []

    def fake_call_claude(prompt: str, **kwargs: Any) -> str:
        calls.append({"prompt": prompt, "kwargs": kwargs})
        return _mock_claude_response(mocked_issues)

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    result = stages_review.review_artifact(
        stage_id,
        artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=fake_call_claude,
    )

    assert len(calls) == 1, "review_artifact must invoke Claude exactly once on cache miss"
    assert result.error is None, f"unexpected reviewer error: {result.error}"
    assert not result.cache_hit
    assert len(result.issues) == len(expected["expected_issues"])

    seen_rule_ids = {issue.rule_id for issue in result.issues}
    expected_rule_ids = {raw["rule_id"] for raw in expected["expected_issues"]}
    assert seen_rule_ids == expected_rule_ids

    for issue in result.issues:
        assert issue.quote and len(issue.quote) >= 10
        assert issue.severity in stages_review.ALLOWED_SEVERITIES
        assert issue.rule_family == issue.rule_id.split("_", 1)[0] or issue.rule_id.startswith(
            issue.rule_family + "_"
        )

    # Severity counts must aggregate accurately.
    expected_counts = {sev: 0 for sev in stages_review.ALLOWED_SEVERITIES}
    for raw in expected["expected_issues"]:
        expected_counts[raw["severity"]] += 1
    assert result.counts == expected_counts


def test_review_artifact_drops_hallucinated_quotes(tmp_path: Path) -> None:
    """Issues whose quote is not a verbatim substring of the artifact must be
    discarded — primary cleanroom anti-hallucination guard.

    Phase 4 / T3: NUMERIC_001 is no longer LLM-active on stage_3 (M1
    closes it deterministically), so this test uses ENTITY_001 — still
    LLM-active in the stage_3 pack — to drive the cleanroom reviewer.
    """

    artifact_path = tmp_path / "fragment.md"
    artifact_path.write_text(
        (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    fake_issues = [
        # Real verbatim quote — must be kept.
        {
            "rule_id": "ENTITY_001",
            "severity": "high",
            "quote": "**Итого** | **105%** |",
            "issue": "real",
            "suggested_fix": "fix",
        },
        # Hallucinated quote — must be dropped.
        {
            "rule_id": "ENTITY_001",
            "severity": "high",
            "quote": "Совершенно несуществующая цитата ровно 30 символов",
            "issue": "ghost",
            "suggested_fix": "fix",
        },
    ]

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    result = stages_review.review_artifact(
        "stage_3",
        artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=lambda prompt, **kwargs: _mock_claude_response(fake_issues),
    )
    assert len(result.issues) == 1
    assert result.issues[0].issue == "real"


def test_review_artifact_drops_unknown_rule_ids(tmp_path: Path) -> None:
    artifact_path = tmp_path / "fragment.md"
    artifact_path.write_text(
        (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    fake_issues = [
        {
            "rule_id": "FAKE_RULE_999",  # not in stage_3 pack
            "severity": "high",
            "quote": "**Итого** | **105%** |",
            "issue": "ghost",
            "suggested_fix": "fix",
        },
    ]

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    result = stages_review.review_artifact(
        "stage_3",
        artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=lambda prompt, **kwargs: _mock_claude_response(fake_issues),
    )
    assert result.issues == []


def test_review_artifact_returns_error_on_empty_response(tmp_path: Path) -> None:
    artifact_path = tmp_path / "fragment.md"
    artifact_path.write_text(
        (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    result = stages_review.review_artifact(
        "stage_3",
        artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=lambda prompt, **kwargs: None,  # simulate timeout / unavailability
    )
    assert result.error is not None
    assert result.issues == []


# ── Cache-key reproducibility ────────────────────────────────────────────────


def test_cache_key_is_reproducible_for_identical_inputs() -> None:
    inputs = dict(
        document="hello",
        rule_pack_yaml="version: 1\nstage: stage_3\n",
        glossary_md="# glossary\n",
        review_prompt_md="# prompt\n",
        mode=stages_review.REVIEW_MODE_INTERNAL,
        severity_policy_version=stages_review.SEVERITY_POLICY_VERSION,
    )
    a = stages_review.compute_review_cache_key(**inputs)
    b = stages_review.compute_review_cache_key(**inputs)
    assert a == b
    assert len(a) == 64


@pytest.mark.parametrize(
    "mutated_field",
    [
        "document",
        "rule_pack_yaml",
        "glossary_md",
        "review_prompt_md",
    ],
)
def test_cache_key_changes_when_any_input_changes(mutated_field: str) -> None:
    inputs: dict[str, Any] = dict(
        document="hello",
        rule_pack_yaml="version: 1\n",
        glossary_md="# glossary\n",
        review_prompt_md="# prompt\n",
        mode=stages_review.REVIEW_MODE_INTERNAL,
        severity_policy_version=stages_review.SEVERITY_POLICY_VERSION,
    )
    base = stages_review.compute_review_cache_key(**inputs)
    inputs[mutated_field] = inputs[mutated_field] + " mutated"
    mutated = stages_review.compute_review_cache_key(**inputs)
    assert base != mutated


def test_cache_key_changes_with_severity_policy_version() -> None:
    base = stages_review.compute_review_cache_key(
        document="d",
        rule_pack_yaml="r",
        glossary_md="g",
        review_prompt_md="p",
        mode=stages_review.REVIEW_MODE_INTERNAL,
        severity_policy_version=1,
    )
    bumped = stages_review.compute_review_cache_key(
        document="d",
        rule_pack_yaml="r",
        glossary_md="g",
        review_prompt_md="p",
        mode=stages_review.REVIEW_MODE_INTERNAL,
        severity_policy_version=2,
    )
    assert base != bumped


def test_review_artifact_cache_hit_skips_claude_call(tmp_path: Path) -> None:
    artifact_path = tmp_path / "fragment.md"
    artifact_path.write_text(
        (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    fake_issues = _issues_for_mock(_expected_for("shareholders_sum_over_100"))
    call_count = {"n": 0}

    def fake_call_claude(prompt: str, **kwargs: Any) -> str:
        call_count["n"] += 1
        return _mock_claude_response(fake_issues)

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    common_kwargs = dict(
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=fake_call_claude,
    )

    first = stages_review.review_artifact("stage_3", artifact_path, **common_kwargs)
    second = stages_review.review_artifact("stage_3", artifact_path, **common_kwargs)

    assert call_count["n"] == 1, "cache hit must avoid the second Claude call"
    assert not first.cache_hit
    assert second.cache_hit
    assert first.cache_key == second.cache_key
    assert len(first.issues) == len(second.issues)


# ── Severity policy + banner behaviour via run_consistency_review ────────────


def _run_review_pipeline(
    tmp_path: Path,
    case: str,
    stage_id: str,
    *,
    strict: bool = False,
    accept_high: bool = False,
    no_review: bool = False,
    force_failure: bool = False,
):
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    args.strict_consistency = strict
    args.accept_high_severity = accept_high
    args.no_consistency_review = no_review

    expected = _expected_for(case)
    mocked_issues = _issues_for_mock(expected)

    if force_failure:
        fake_call = lambda prompt, **kwargs: None
    else:
        fake_call = lambda prompt, **kwargs: _mock_claude_response(mocked_issues)

    # Patch call_claude module-wide for run_consistency_review (which doesn't
    # accept call_claude_fn — orchestrator-level entry point).
    # Patch the binding inside stages_review (it does `from core_support
    # import call_claude` so the symbol lives in the stages_review module).
    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id=stage_id,
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    return outcome, artifact_path


def test_default_mode_inserts_banner_and_marks_completed_with_warnings(
    tmp_path: Path,
) -> None:
    outcome, artifact_path = _run_review_pipeline(
        tmp_path, "authority_license_revocation", "stage_6"
    )
    assert outcome.status == "completed_with_warnings"
    assert outcome.has_high
    text = artifact_path.read_text(encoding="utf-8")
    assert stages_review.BANNER_START in text
    assert stages_review.BANNER_END in text
    assert "WARNING" in text or "ВНИМАНИЕ" in text
    assert outcome.report_path is not None
    report = outcome.report_path.read_text(encoding="utf-8")
    assert "AUTHORITY_001" in report


def test_strict_consistency_marks_failed_on_high(tmp_path: Path) -> None:
    outcome, _ = _run_review_pipeline(
        tmp_path, "authority_license_revocation", "stage_6", strict=True
    )
    assert outcome.status == "failed"
    assert outcome.has_high


def test_accept_high_severity_skips_banner_and_marks_completed(tmp_path: Path) -> None:
    outcome, artifact_path = _run_review_pipeline(
        tmp_path, "authority_license_revocation", "stage_6", accept_high=True
    )
    assert outcome.status == "completed"
    assert outcome.has_high
    text = artifact_path.read_text(encoding="utf-8")
    assert stages_review.BANNER_START not in text
    # Report still exists with the issues.
    assert outcome.report_path is not None
    assert "AUTHORITY_001" in outcome.report_path.read_text(encoding="utf-8")


def test_no_consistency_review_skips_entirely(tmp_path: Path) -> None:
    outcome, artifact_path = _run_review_pipeline(
        tmp_path, "authority_license_revocation", "stage_6", no_review=True
    )
    assert outcome.skipped is True
    assert outcome.status == "completed"
    text = artifact_path.read_text(encoding="utf-8")
    assert stages_review.BANNER_START not in text
    assert outcome.report_path is None


def test_reviewer_failure_marks_stage_failed(tmp_path: Path) -> None:
    outcome, _ = _run_review_pipeline(
        tmp_path,
        "authority_license_revocation",
        "stage_6",
        force_failure=True,
    )
    assert outcome.status == "failed"
    assert outcome.result is not None and outcome.result.error is not None
    # Report must still be written so the operator can see the failure cause.
    assert outcome.report_path is not None
    assert outcome.report_path.exists()


def test_banner_is_idempotent_across_reruns(tmp_path: Path) -> None:
    """Re-running review must not stack banners in the artifact.

    Calls ``run_consistency_review`` twice in a row WITHOUT rewriting the
    artifact in between, so the second call sees the banner from the first
    call and must replace it (not append).
    """

    case = "authority_license_revocation"
    stage_id = "stage_6"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    expected = _expected_for(case)
    mocked_issues = _issues_for_mock(expected)
    fake_call = lambda prompt, **kwargs: _mock_claude_response(mocked_issues)

    # Patch the binding inside stages_review (it does `from core_support
    # import call_claude` so the symbol lives in the stages_review module).
    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        stages_review.run_consistency_review(
            stage_id=stage_id,
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
        text_after_first = artifact_path.read_text(encoding="utf-8")

        stages_review.run_consistency_review(
            stage_id=stage_id,
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
        text_after_second = artifact_path.read_text(encoding="utf-8")
    finally:
        stages_review.call_claude = original_call

    assert text_after_first == text_after_second
    assert text_after_second.count(stages_review.BANNER_START) == 1
    assert text_after_second.count(stages_review.BANNER_END) == 1


# ── Banner helpers ───────────────────────────────────────────────────────────


def test_strip_warning_banner_is_no_op_when_absent() -> None:
    text = "# Title\n\nbody\n"
    assert stages_review.strip_warning_banner(text) == text


def test_strip_warning_banner_removes_block_with_marker() -> None:
    text = (
        f"{stages_review.BANNER_START}\n"
        f"> ⚠️ warning\n"
        f"{stages_review.BANNER_END}\n\n"
        f"# Title\n"
    )
    assert stages_review.strip_warning_banner(text) == "# Title\n"


# ── Rule-pack loader ─────────────────────────────────────────────────────────


def test_active_rules_filter_drops_empty_actuators() -> None:
    pack = {
        "stage": "stage_3",
        "rules": [
            {"id": "AUTHORITY_001", "llm_check_prompt": "  ", "forbidden_pattern": ""},
            {"id": "AUTHORITY_002", "llm_check_prompt": "do something"},
            {"id": "AUTHORITY_003", "forbidden_pattern": "regex"},
        ],
    }
    active = stages_review.active_rules(pack)
    active_ids = {r["id"] for r in active}
    assert active_ids == {"AUTHORITY_002", "AUTHORITY_003"}


def test_load_rule_pack_validates_stage_id() -> None:
    with pytest.raises(ValueError):
        stages_review.load_rule_pack("nonexistent_stage", RULE_PACKS_DIR)


def test_load_rule_pack_returns_raw_yaml() -> None:
    parsed, raw = stages_review.load_rule_pack("stage_3", RULE_PACKS_DIR)
    assert parsed["stage"] == "stage_3"
    assert "AUTHORITY_001" in raw  # raw text must be the actual YAML body


# ── Phase 2 follow-up fixes (peer-AI review feedback) ────────────────────────


def test_severity_is_canonical_from_rule_pack(tmp_path: Path) -> None:
    """Reviewer must not be able to downgrade a high-severity rule to medium
    by returning a different `severity` field — the rule pack is the single
    source of truth for severity, otherwise --strict-consistency could be
    silently bypassed by an unreliable reviewer.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    # AUTHORITY_001 is `severity: high` in rule_packs/stage_6.yaml.
    fake_issues = [
        {
            "rule_id": "AUTHORITY_001",
            "severity": "medium",  # reviewer attempts a downgrade
            "quote": "Если Т-Технологии отзовут банковскую лицензию у Точки",
            "issue": "downgraded",
            "suggested_fix": "fix",
        }
    ]

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    result = stages_review.review_artifact(
        "stage_6",
        artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=lambda prompt, **kwargs: _mock_claude_response(fake_issues),
    )
    assert len(result.issues) == 1
    assert result.issues[0].severity == "high"
    assert result.counts["high"] == 1
    assert result.counts["medium"] == 0


def test_strict_consistency_not_bypassed_by_reviewer_severity_downgrade(
    tmp_path: Path,
) -> None:
    """End-to-end: even if the reviewer claims the issue is `medium`,
    --strict-consistency must still fail because the rule pack defines
    AUTHORITY_001 as high.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    args.strict_consistency = True

    fake_issues = [
        {
            "rule_id": "AUTHORITY_001",
            "severity": "low",  # reviewer attempts an even more aggressive downgrade
            "quote": "Если Т-Технологии отзовут банковскую лицензию у Точки",
            "issue": "downgraded",
            "suggested_fix": "fix",
        }
    ]
    fake_call = lambda prompt, **kwargs: _mock_claude_response(fake_issues)

    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert outcome.status == "failed"
    assert outcome.has_high


def test_cache_key_stable_across_runs_when_banner_already_present(tmp_path: Path) -> None:
    """The cache key for an artifact must NOT depend on whether a Stage 8a
    banner was previously inserted — otherwise the second review call
    (which reads the banner-stamped file) would miss the cache and burn an
    extra Claude call. Strip-the-banner-first invariant.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    fake_issues = _issues_for_mock(_expected_for(case))
    call_count = {"n": 0}

    def fake_call(prompt: str, **kwargs: Any) -> str:
        call_count["n"] += 1
        return _mock_claude_response(fake_issues)

    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        first = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
        # Sanity: first run inserted a banner.
        assert stages_review.BANNER_START in artifact_path.read_text(encoding="utf-8")

        second = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert call_count["n"] == 1, "second run must reuse the cache despite the inserted banner"
    assert first.result is not None and second.result is not None
    assert first.result.cache_key == second.result.cache_key
    assert second.result.cache_hit is True


def test_quote_validation_does_not_match_against_banner(tmp_path: Path) -> None:
    """A quote that exists ONLY in the consistency banner (and not in the
    underlying artifact) must be rejected. Otherwise a reviewer could `quote`
    its own previous warning back to itself and pass the substring check.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    # Build a synthetic artifact with a leading banner whose body contains a
    # phrase that does NOT appear in the underlying fixture.
    banner_phrase = "BANNER_ONLY_PHRASE_for_test_must_not_match"
    bannered = (
        f"{stages_review.BANNER_START}\n"
        f"> {banner_phrase}\n"
        f"{stages_review.BANNER_END}\n\n"
        f"{fixture_md}"
    )
    artifact_path.write_text(bannered, encoding="utf-8")

    fake_issues = [
        {
            "rule_id": "AUTHORITY_001",
            "severity": "high",
            "quote": banner_phrase,  # only present in the stripped banner
            "issue": "should be dropped",
            "suggested_fix": "fix",
        }
    ]

    result = stages_review.review_artifact(
        "stage_6",
        artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        processing_dir=args.processing_dir,
        call_claude_fn=lambda prompt, **kwargs: _mock_claude_response(fake_issues),
    )
    assert result.issues == []


def test_review_skipped_when_rule_pack_has_no_llm_active_rules(tmp_path: Path) -> None:
    """Stage 5 in Phase 2 has no llm_check_prompt fields filled. Even when
    --review-stage-5 is enabled, the orchestrator-level entry point must
    short-circuit without contacting Claude — otherwise a transient timeout
    would hard-fail Stage 5.
    """

    artifact_path = tmp_path / "stage_5_artifact.md"
    artifact_path.write_text(
        "# Facts and Figures (test)\n\nSome metric: **42%** [^1]\n",
        encoding="utf-8",
    )

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    args.review_stage_5 = True

    call_count = {"n": 0}

    def must_not_be_called(prompt: str, **kwargs: Any) -> str:
        call_count["n"] += 1
        return _mock_claude_response([])

    original_call = stages_review.call_claude
    stages_review.call_claude = must_not_be_called
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_5",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert call_count["n"] == 0, "must not call the LLM for an empty rule pack"
    assert outcome.skipped is True
    assert outcome.status == "completed"
    assert outcome.skip_reason and "empty rule pack" in outcome.skip_reason


# ── Phase 3 — M5-light regex linter ──────────────────────────────────────────


def test_consistency_issue_default_source_is_llm() -> None:
    """Phase 2 cached payloads and direct constructors must keep the
    pre-Phase-3 behavior — only the regex path tags issues explicitly.
    """

    issue = stages_review.ConsistencyIssue(
        rule_id="AUTHORITY_001",
        rule_family="AUTHORITY",
        severity="high",
        quote="some verbatim string",
        issue="x",
        suggested_fix="y",
    )
    assert issue.source == stages_review.ISSUE_SOURCE_LLM


def test_lint_authority_pattern_matches_fixture(tmp_path: Path) -> None:
    """The canonical fixture must hit AUTHORITY_001 and METHODOLOGY_001
    via the deterministic regex actuator — no Claude involved.
    """

    fixture_md = (FIXTURES_DIR / "authority_license_revocation.md").read_text(
        encoding="utf-8"
    )
    rule_pack, _ = stages_review.load_rule_pack("stage_6", RULE_PACKS_DIR)
    issues = stages_review.lint_artifact_with_patterns(
        "stage_6",
        fixture_md,
        rule_pack,
        logger=_silent_review_logger(),
    )

    rule_ids = {i.rule_id for i in issues}
    assert rule_ids == {"AUTHORITY_001", "METHODOLOGY_001"}
    for issue in issues:
        assert issue.source == stages_review.ISSUE_SOURCE_REGEX
        assert issue.severity == "high"  # canonical from rule pack
        assert "Т-Технологии" in issue.quote
        assert "банковскую лицензию" in issue.quote
        # rule_family must be inferred consistently with the LLM path.
        assert issue.rule_family in {"AUTHORITY", "METHODOLOGY"}


def test_lint_authority_pattern_skips_regulator_subject() -> None:
    """Whitelist regex must not flag legitimate ЦБ/Банк-России phrasings.

    Without this guard the report would be flooded with FPs every time
    Stage 6 mentions the regulator's actual prerogative.
    """

    legitimate_text = (
        "## Risks\n\n"
        "В предельном сценарии ЦБ отзовёт банковскую лицензию у нарушителя — "
        "это полномочие Банка России по ст. 20 ФЗ «О банках».\n\n"
        "Регулятор также может аннулировать банковскую лицензию.\n"
    )
    rule_pack, _ = stages_review.load_rule_pack("stage_6", RULE_PACKS_DIR)
    issues = stages_review.lint_artifact_with_patterns(
        "stage_6",
        legitimate_text,
        rule_pack,
        logger=_silent_review_logger(),
    )
    assert issues == []


def test_lint_authority_pattern_catches_passive_voice() -> None:
    """The extended regex (Phase 3, post-peer-review) must catch the
    inverted ordering: лицензия + passive verb + subj в творительном.

    Without this the M5-light pre-LLM gate misses idiomatic phrasings
    that are common in stress-test sections of strategy artifacts.
    """

    rule_pack, _ = stages_review.load_rule_pack("stage_6", RULE_PACKS_DIR)
    samples = [
        "Банковская лицензия будет отозвана акционером в 2026 году.",
        "Банковская лицензия отозвана советом директоров без согласования с ЦБ.",
    ]
    for sample in samples:
        issues = stages_review.lint_artifact_with_patterns(
            "stage_6",
            sample,
            rule_pack,
            logger=_silent_review_logger(),
        )
        rule_ids = {i.rule_id for i in issues}
        assert "AUTHORITY_001" in rule_ids, f"missed passive form: {sample!r}"


def test_lint_authority_pattern_catches_verbal_noun_ordering() -> None:
    """The extended regex must catch verbal-noun-led phrasings such as
    'При отзыве банковской лицензии материнской компанией ...' — the
    actor surfaces AFTER the license phrase, not before.
    """

    rule_pack, _ = stages_review.load_rule_pack("stage_6", RULE_PACKS_DIR)
    samples = [
        "При отзыве банковской лицензии материнской компанией клиенты мигрируют в материнский банк.",
        "Лишение банковской лицензии инвестором не предусмотрено законом.",
        "Аннулирование банковской лицензии акционером приведёт к закрытию операций.",
    ]
    for sample in samples:
        issues = stages_review.lint_artifact_with_patterns(
            "stage_6",
            sample,
            rule_pack,
            logger=_silent_review_logger(),
        )
        rule_ids = {i.rule_id for i in issues}
        assert "AUTHORITY_001" in rule_ids, f"missed noun-led form: {sample!r}"


def test_lint_authority_pattern_does_not_match_regulator_in_passive() -> None:
    """The new alternations must not flag legitimate regulator-as-actor
    phrasings even when the wording is passive or noun-led.
    """

    rule_pack, _ = stages_review.load_rule_pack("stage_6", RULE_PACKS_DIR)
    negatives = [
        "Банковская лицензия отозвана ЦБ за нарушения нормативов.",
        "При отзыве банковской лицензии Банком России активируется план.",
        "Лишение банковской лицензии — прерогатива регулятора.",
    ]
    for sample in negatives:
        issues = stages_review.lint_artifact_with_patterns(
            "stage_6",
            sample,
            rule_pack,
            logger=_silent_review_logger(),
        )
        assert issues == [], f"false positive on regulator-as-actor: {sample!r}"


def test_lint_only_runs_for_rules_with_forbidden_pattern() -> None:
    """A rule pack with no filled forbidden_pattern fields must yield no
    issues even if it has llm_check_prompt fields. Stage 3 in Phase 3 is
    exactly this shape and is the canonical regression test.
    """

    rule_pack, _ = stages_review.load_rule_pack("stage_3", RULE_PACKS_DIR)
    issues = stages_review.lint_artifact_with_patterns(
        "stage_3",
        "any artifact text",
        rule_pack,
        logger=_silent_review_logger(),
    )
    assert issues == []


def test_lint_raises_on_invalid_regex(tmp_path: Path) -> None:
    """A misconfigured rule pack (broken regex) must raise ValueError so the
    orchestrator treats it as a setup failure — same severity as malformed
    YAML. Silently skipping the bad rule is dangerous for future pattern-only
    stages where the LLM actuator would not rescue the gap.
    """

    rule_pack = {
        "stage": "stage_6",
        "rules": [
            {
                "id": "AUTHORITY_001",
                "severity": "high",
                "description": "broken",
                "forbidden_pattern": "(",  # invalid regex
            },
        ],
    }
    with pytest.raises(ValueError, match="AUTHORITY_001"):
        stages_review.lint_artifact_with_patterns(
            "stage_6",
            "any artifact text",
            rule_pack,
            logger=_silent_review_logger(),
        )


def test_run_consistency_review_fails_setup_on_invalid_regex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end: a rule pack with a broken regex makes the orchestrator
    flip the stage to `failed`, no Claude call, no banner inserted.
    """

    synthetic_pack = {
        "stage": "stage_6",
        "version": 99,
        "rules": [
            {
                "id": "AUTHORITY_001",
                "severity": "high",
                "description": "broken setup",
                "rationale": "test",
                "requires_source_check": False,
                "forbidden_pattern": "(",  # invalid regex
                "llm_check_prompt": "",
            }
        ],
    }
    monkeypatch.setattr(
        stages_review,
        "load_rule_pack",
        lambda stage_id, rule_packs_dir: (synthetic_pack, ""),
    )

    artifact_path = tmp_path / "art.md"
    artifact_path.write_text("# Strategy fragment\n", encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    call_count = {"n": 0}

    def must_not_be_called(prompt: str, **kwargs: Any) -> str:
        call_count["n"] += 1
        return _mock_claude_response([])

    original_call = stages_review.call_claude
    stages_review.call_claude = must_not_be_called
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert outcome.status == "failed"
    assert call_count["n"] == 0, "Claude must not be called when setup fails"
    assert outcome.report_path is None, (
        "no report is written for setup errors — failure surfaces in stage status"
    )
    # Artifact must be untouched (no banner inserted).
    assert stages_review.BANNER_START not in artifact_path.read_text(encoding="utf-8")


def test_dedup_merges_regex_and_llm_on_same_rule_quote() -> None:
    """Phase 3 dedup invariant: same (rule_id, normalized quote) collapses
    to a single issue, regex stays primary (verbatim quote), LLM's
    suggested_fix is merged into the primary entry.
    """

    regex_issue = stages_review.ConsistencyIssue(
        rule_id="AUTHORITY_001",
        rule_family="AUTHORITY",
        severity="high",
        quote="Т-Технологии отзовут банковскую лицензию",
        issue="pattern matched",
        suggested_fix="",
        source=stages_review.ISSUE_SOURCE_REGEX,
    )
    llm_issue = stages_review.ConsistencyIssue(
        rule_id="AUTHORITY_001",
        rule_family="AUTHORITY",
        severity="high",
        # Whitespace difference must not break the merge.
        quote="Т-Технологии   отзовут\nбанковскую лицензию",
        issue="reviewer narrative",
        suggested_fix="Reformulate via добровольная сдача лицензии.",
        source=stages_review.ISSUE_SOURCE_LLM,
    )

    merged = stages_review.dedup_issues([regex_issue, llm_issue])
    assert len(merged) == 1
    out = merged[0]
    assert out.source == stages_review.ISSUE_SOURCE_REGEX
    assert out.quote == regex_issue.quote  # primary keeps verbatim regex match
    assert "добровольная сдача" in out.suggested_fix
    assert out.issue == "pattern matched"  # primary narrative kept


def test_dedup_keeps_distinct_rule_ids_for_same_quote() -> None:
    """AUTHORITY_001 and METHODOLOGY_001 share the same regex; both must
    remain in the report even though the quote is identical — different
    rule_ids → different issues by design.
    """

    quote = "Т-Технологии отзовут банковскую лицензию"
    issues = [
        stages_review.ConsistencyIssue(
            rule_id="AUTHORITY_001",
            rule_family="AUTHORITY",
            severity="high",
            quote=quote,
            issue="",
            suggested_fix="",
            source=stages_review.ISSUE_SOURCE_REGEX,
        ),
        stages_review.ConsistencyIssue(
            rule_id="METHODOLOGY_001",
            rule_family="METHODOLOGY",
            severity="high",
            quote=quote,
            issue="",
            suggested_fix="",
            source=stages_review.ISSUE_SOURCE_REGEX,
        ),
    ]
    merged = stages_review.dedup_issues(issues)
    assert {i.rule_id for i in merged} == {"AUTHORITY_001", "METHODOLOGY_001"}


def test_run_consistency_review_emits_regex_issues_for_fixture(
    tmp_path: Path,
) -> None:
    """End-to-end: the fixture goes through run_consistency_review with a
    mocked LLM that returns nothing, but the regex pass alone must surface
    AUTHORITY_001 + METHODOLOGY_001 as high-severity issues and trigger
    the banner.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    # LLM returns no findings; regex alone must trigger high-severity.
    fake_call = lambda prompt, **kwargs: _mock_claude_response([])

    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert outcome.status == "completed_with_warnings"
    assert outcome.has_high
    assert outcome.result is not None
    rule_ids = {i.rule_id for i in outcome.result.issues}
    assert {"AUTHORITY_001", "METHODOLOGY_001"} <= rule_ids
    # Each surfaced issue is tagged as regex (LLM returned []).
    for issue in outcome.result.issues:
        assert issue.source == stages_review.ISSUE_SOURCE_REGEX

    report = outcome.report_path.read_text(encoding="utf-8")
    # Language is "ru" in the test args, so the label is localized; the
    # source tag itself stays in English (regex|llm) on both locales.
    assert "Источник" in report or "Source" in report
    assert "`regex`" in report
    assert "AUTHORITY_001" in report
    assert "METHODOLOGY_001" in report


def test_run_consistency_review_merges_regex_and_llm_sources(
    tmp_path: Path,
) -> None:
    """When both actuators flag the same rule on overlapping quotes, the
    final report must contain both regex-only (M5) and LLM-only entries
    where quotes differ, plus merged entries where they collide.

    For the canonical fixture the regex captures
    "Т-Технологии отзовут банковскую лицензию" and the (mocked) LLM
    reports the longer "Если Т-Технологии отзовут банковскую лицензию у
    Точки" — those normalize to different quotes, so dedup keeps both.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    mocked_issues = _issues_for_mock(_expected_for(case))
    fake_call = lambda prompt, **kwargs: _mock_claude_response(mocked_issues)

    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert outcome.result is not None
    sources_per_rule: dict[str, set[str]] = {}
    for issue in outcome.result.issues:
        sources_per_rule.setdefault(issue.rule_id, set()).add(issue.source)

    # Both AUTHORITY_001 and METHODOLOGY_001 must have at least one regex
    # entry AND at least one llm entry — proving the merge pipeline ran
    # both actuators end-to-end.
    for rule_id in ("AUTHORITY_001", "METHODOLOGY_001"):
        assert rule_id in sources_per_rule, f"{rule_id} missing from report"
        assert sources_per_rule[rule_id] == {
            stages_review.ISSUE_SOURCE_REGEX,
            stages_review.ISSUE_SOURCE_LLM,
        }, f"{rule_id} sources={sources_per_rule[rule_id]!r}"


def test_run_consistency_review_dedups_when_quotes_align(tmp_path: Path) -> None:
    """If the LLM happens to quote the exact same substring the regex
    produces, the merge step must collapse to one issue per rule_id with
    the LLM's suggested_fix merged in.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    # Mock LLM to return the SAME substring the regex captures.
    aligned_quote = "Т-Технологии отзовут банковскую лицензию"
    mocked_issues = [
        {
            "rule_id": "AUTHORITY_001",
            "severity": "high",
            "quote": aligned_quote,
            "issue": "llm narrative",
            "suggested_fix": "Reformulate via добровольная сдача.",
        },
        {
            "rule_id": "METHODOLOGY_001",
            "severity": "high",
            "quote": aligned_quote,
            "issue": "llm methodology narrative",
            "suggested_fix": "Use feasible falsifier.",
        },
    ]

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    fake_call = lambda prompt, **kwargs: _mock_claude_response(mocked_issues)
    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert outcome.result is not None
    by_rule: dict[str, list[stages_review.ConsistencyIssue]] = {}
    for issue in outcome.result.issues:
        by_rule.setdefault(issue.rule_id, []).append(issue)

    for rule_id in ("AUTHORITY_001", "METHODOLOGY_001"):
        entries = by_rule.get(rule_id, [])
        assert len(entries) == 1, (
            f"{rule_id}: expected single merged entry, got "
            f"{[(e.source, e.quote) for e in entries]}"
        )
        merged = entries[0]
        assert merged.source == stages_review.ISSUE_SOURCE_REGEX
        assert merged.suggested_fix, (
            f"{rule_id}: LLM suggested_fix must be merged into regex primary"
        )


def test_run_consistency_review_pattern_only_stage_no_llm_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Synthetic rule pack with regex but no llm_check_prompt: the regex
    pass must run, but the orchestrator must NOT contact Claude.
    """

    # Inline rule pack: only forbidden_pattern, no llm_check_prompt.
    synthetic_pack = {
        "stage": "stage_6",
        "version": 99,
        "rules": [
            {
                "id": "AUTHORITY_001",
                "severity": "high",
                "description": "pattern-only test rule",
                "rationale": "test",
                "requires_source_check": False,
                "forbidden_pattern": r"trigger-string",
                "llm_check_prompt": "",
            }
        ],
    }
    synthetic_yaml = "stage: stage_6\nversion: 99\nrules: []\n"  # only the YAML text matters for cache key

    def fake_load_rule_pack(stage_id, rule_packs_dir):
        return synthetic_pack, synthetic_yaml

    monkeypatch.setattr(stages_review, "load_rule_pack", fake_load_rule_pack)

    artifact_path = tmp_path / "art.md"
    artifact_path.write_text(
        "Some content with trigger-string embedded for the regex.\n",
        encoding="utf-8",
    )

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    call_count = {"n": 0}

    def must_not_be_called(prompt: str, **kwargs: Any) -> str:
        call_count["n"] += 1
        return _mock_claude_response([])

    original_call = stages_review.call_claude
    stages_review.call_claude = must_not_be_called
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    assert call_count["n"] == 0, "pattern-only stage must not invoke Claude"
    assert not outcome.skipped, "pattern-only stage must still produce a report"
    assert outcome.result is not None
    assert len(outcome.result.issues) == 1
    assert outcome.result.issues[0].source == stages_review.ISSUE_SOURCE_REGEX
    assert outcome.result.issues[0].quote == "trigger-string"
    assert outcome.has_high
    assert outcome.status == "completed_with_warnings"
    report = outcome.report_path.read_text(encoding="utf-8")
    assert "`regex`" in report
    assert "AUTHORITY_001" in report


def test_sanity_report_includes_source_for_each_issue(tmp_path: Path) -> None:
    """The rendered report must surface the actuator for every issue so
    operators can tell deterministic hits from model judgments at a glance.
    """

    case = "authority_license_revocation"
    fixture_md = (FIXTURES_DIR / f"{case}.md").read_text(encoding="utf-8")
    artifact_path = tmp_path / f"{case}.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    fake_call = lambda prompt, **kwargs: _mock_claude_response(
        _issues_for_mock(_expected_for(case))
    )
    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_6",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
        )
    finally:
        stages_review.call_claude = original_call

    report = outcome.report_path.read_text(encoding="utf-8")
    # H3 issue header followed shortly by a Source/Источник line.
    issue_block_count = report.count("###")
    # Label is localized; tag content stays in English regex/llm.
    source_label_count = report.count("**Source:**") + report.count(
        "**Источник:**"
    )
    assert source_label_count == issue_block_count, (
        f"each H3 issue must have a Source line; got {source_label_count} "
        f"Source lines for {issue_block_count} H3 headers"
    )
    assert "`regex`" in report or "`llm`" in report


def test_pattern_active_rules_filter() -> None:
    """The pack loader returns only rules with a non-empty forbidden_pattern."""

    pack = {
        "stage": "stage_6",
        "rules": [
            {"id": "AUTHORITY_001", "forbidden_pattern": "x"},
            {"id": "AUTHORITY_002", "forbidden_pattern": "   "},  # whitespace only
            {"id": "AUTHORITY_003", "forbidden_pattern": ""},
            {"id": "AUTHORITY_004", "llm_check_prompt": "only LLM"},
        ],
    }
    active = stages_review._pattern_active_rules(pack)
    assert {r["id"] for r in active} == {"AUTHORITY_001"}


# ── Phase 4 — M1 structural JSON validator (stage_3) ─────────────────────────

import stages_m1  # noqa: E402


def _load_input_fixture(case: str) -> dict:
    path = FIXTURES_DIR / f"{case}.input.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _stage_3_rule_pack() -> dict:
    pack, _ = stages_review.load_rule_pack("stage_3", RULE_PACKS_DIR)
    return pack


# ── 4.1.A — issue_source extension ──────────────────────────────────────────


def test_m1_validator_source_constant_registered() -> None:
    """ISSUE_SOURCE_M1_VALIDATOR is part of the allowed set, and the default
    ConsistencyIssue source stays ``llm`` so Phase 2 cached payloads remain
    valid (no severity-policy-version bump per T6).
    """

    assert stages_review.ISSUE_SOURCE_M1_VALIDATOR == "m1_validator"
    assert (
        stages_review.ISSUE_SOURCE_M1_VALIDATOR
        in stages_review.ALLOWED_ISSUE_SOURCES
    )
    issue = stages_review.ConsistencyIssue(
        rule_id="ENTITY_001",
        rule_family="ENTITY",
        severity="high",
        quote="x" * 12,
        issue="y",
        suggested_fix="z",
    )
    assert issue.source == stages_review.ISSUE_SOURCE_LLM


# ── 4.1.B — parse_and_validate_schema ───────────────────────────────────────


def test_parse_schema_ok_for_minimal_valid_payload() -> None:
    payload = {
        "entities": [],
        "shareholders": [],
        "executives": [],
        "circles": [],
        "appointments": [],
        "external_speakers": [],
        "metadata": {
            "as_of_date": None,
            "data_completeness": "full",
            "notes": "",
        },
    }
    res = stages_m1.parse_and_validate_schema(payload)
    assert res.ok is True
    assert res.errors == []
    assert res.feedback == ""


def test_parse_schema_ok_for_all_three_input_fixtures() -> None:
    for case in (
        "shareholders_sum_over_100",
        "entity_catalytic_invest_finance",
        "circles_double_count",
    ):
        payload = _load_input_fixture(case)
        res = stages_m1.parse_and_validate_schema(payload)
        assert res.ok, f"{case} schema errors: {res.errors}"


def test_parse_schema_missing_top_level_key() -> None:
    payload = {
        "entities": [],
        "shareholders": [],
        # missing "executives", "circles", etc.
        "metadata": {
            "as_of_date": None,
            "data_completeness": "full",
            "notes": "",
        },
    }
    res = stages_m1.parse_and_validate_schema(payload)
    assert res.ok is False
    assert any("missing required key" in e for e in res.errors)
    # Feedback is suitable for embedding into the retry prompt.
    assert "schema" in res.feedback.lower()


def test_parse_schema_rejects_unknown_entity_type() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["entities"][0]["entity_type"] = "alien"
    res = stages_m1.parse_and_validate_schema(payload)
    assert res.ok is False
    assert any("entity_type" in e for e in res.errors)


def test_parse_schema_rejects_duplicate_entity_id() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["entities"].append(dict(payload["entities"][0]))  # same entity_id
    res = stages_m1.parse_and_validate_schema(payload)
    assert res.ok is False
    assert any("duplicate id" in e for e in res.errors)


def test_parse_schema_rejects_dangling_entity_id_ref() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["shareholders"][0]["entity_id_ref"] = "no_such_entity"
    res = stages_m1.parse_and_validate_schema(payload)
    assert res.ok is False
    assert any("entity_id_ref" in e for e in res.errors)


def test_parse_schema_rejects_short_evidence_quote() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["shareholders"][0]["evidence_quote"] = "short"
    res = stages_m1.parse_and_validate_schema(payload)
    assert res.ok is False
    assert any("evidence_quote" in e for e in res.errors)


def test_parse_schema_rejects_payload_that_is_not_an_object() -> None:
    res = stages_m1.parse_and_validate_schema(["not", "an", "object"])
    assert res.ok is False
    assert any("expected object" in e for e in res.errors)


# ── 4.1.C — validate_stage_3_entities — domain rules ────────────────────────


def test_validate_entities_finds_alias_duplicate() -> None:
    payload = _load_input_fixture("entity_catalytic_invest_finance")
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    rule_ids = {f.rule_id for f in outcome.findings}
    assert "ENTITY_001" in rule_ids
    # Alias-based duplicate is blocking high.
    ent_findings = [f for f in outcome.findings if f.rule_id == "ENTITY_001"]
    assert any(f.blocking for f in ent_findings)
    assert all(f.severity == "high" for f in ent_findings)


def test_validate_entities_finds_legal_name_duplicate() -> None:
    payload = {
        "entities": [
            {
                "entity_id": "x1",
                "legal_name": "Catalytic People",
                "aliases": [],
                "entity_type": "legal_entity",
            },
            {
                "entity_id": "x2",
                "legal_name": "  catalytic   people ",  # whitespace + case
                "aliases": [],
                "entity_type": "legal_entity",
            },
        ],
        "shareholders": [],
        "executives": [],
        "circles": [],
        "appointments": [],
        "external_speakers": [],
        "metadata": {
            "as_of_date": None,
            "data_completeness": "full",
            "notes": "",
        },
    }
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    assert any(f.rule_id == "ENTITY_001" and f.blocking for f in outcome.findings)


def test_validate_numeric_sum_over_100_blocking_high() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    numeric = [f for f in outcome.findings if f.rule_id == "NUMERIC_001"]
    assert len(numeric) == 1
    assert numeric[0].blocking is True
    assert numeric[0].severity == "high"
    # The narrative must surface the actual sum (105).
    assert "105" in numeric[0].issue


def test_validate_numeric_sum_within_tolerance_no_finding() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    # Adjust to a legitimate 60 + 35 + 5 = 100% table.
    payload["shareholders"][2]["share_pct"] = 5.0
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    assert not [f for f in outcome.findings if f.rule_id == "NUMERIC_001"]


def test_validate_numeric_sum_partial_data_non_blocking_medium() -> None:
    """With ``data_completeness='partial'`` (or a row flagged is_partial,
    or meaningful notes), the sum mismatch must downgrade to medium and
    NOT block 3b rendering.
    """

    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["metadata"]["data_completeness"] = "partial"
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    numeric = [f for f in outcome.findings if f.rule_id == "NUMERIC_001"]
    assert len(numeric) == 1
    assert numeric[0].blocking is False
    assert numeric[0].severity == "medium"


def test_validate_numeric_sum_meaningful_notes_downgrade() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["metadata"]["notes"] = (
        "Долю менеджмента указали по верхней оценке опционной программы; "
        "точное число будет раскрыто в годовом отчёте."
    )
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    numeric = [f for f in outcome.findings if f.rule_id == "NUMERIC_001"]
    assert len(numeric) == 1
    assert numeric[0].blocking is False
    assert numeric[0].severity == "medium"


def test_validate_numeric_placeholder_notes_does_not_downgrade() -> None:
    """Per Q3 calibration: '-', 'n/a' и т.п. must NOT count as a real
    disclaimer — otherwise a careless operator could silently bypass the
    blocking gate by typing a dash.
    """

    for placeholder in ("-", "n/a", "  ", "N.A.", "—", "...", "?"):
        payload = _load_input_fixture("shareholders_sum_over_100")
        payload["metadata"]["notes"] = placeholder
        outcome = stages_m1.validate_stage_3_entities(
            payload, rule_pack=_stage_3_rule_pack()
        )
        numeric = [f for f in outcome.findings if f.rule_id == "NUMERIC_001"]
        assert numeric, f"placeholder {placeholder!r} bypassed the gate"
        assert numeric[0].blocking is True
        assert numeric[0].severity == "high"


def test_validate_numeric_row_is_partial_downgrade() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["shareholders"][2]["is_partial"] = True
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    numeric = [f for f in outcome.findings if f.rule_id == "NUMERIC_001"]
    assert len(numeric) == 1
    assert numeric[0].blocking is False
    assert numeric[0].severity == "medium"


def test_validate_methodology_double_count() -> None:
    """Canonical fixture triggers BOTH the unit_name overlap check
    (RKO appears under named_leader and unnamed_leader categories) AND
    the entity overlap check (ivanov_ii appears as named_leader and as
    unnamed_member). Both are blocking high.
    """

    payload = _load_input_fixture("circles_double_count")
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    meth = [f for f in outcome.findings if f.rule_id == "METHODOLOGY_001"]
    assert len(meth) == 2
    assert all(f.blocking for f in meth)
    # One finding describes the unit double-count; the other the
    # entity double-count.
    quotes = [f.quote for f in meth]
    assert any("'rko'" in q.lower() or "rko" in q.lower() for q in quotes)
    assert any("ivanov_ii" in q for q in quotes)


def test_validate_methodology_unit_name_only_double_count() -> None:
    """Pure unit_name overlap without entity overlap — RKO recorded in two
    different category rows but with NO entity listed in either. This is
    the precise defect described by the markdown fixture (unit appears in
    both sections with leader unattributed in one of them) and must be
    caught by the new unit_name check.
    """

    payload = _load_input_fixture("circles_double_count")
    # Strip entity references so only the unit_name overlap remains.
    for circle in payload["circles"]:
        circle["named_leaders"] = []
        circle["unnamed_members"] = []
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    meth = [f for f in outcome.findings if f.rule_id == "METHODOLOGY_001"]
    assert len(meth) == 1
    assert meth[0].blocking is True
    assert "rko" in meth[0].quote.lower()


def test_validate_methodology_no_finding_when_units_differ() -> None:
    """Different unit_names under different categories must NOT trigger
    the rule — only same unit across categories is a defect.
    """

    payload = _load_input_fixture("circles_double_count")
    # Rename one of the RKO rows so the units no longer overlap.
    payload["circles"][1]["unit_name"] = "Бэк-офис"
    payload["circles"][1]["named_leaders"] = []
    payload["circles"][1]["unnamed_members"] = []
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    assert not [f for f in outcome.findings if f.rule_id == "METHODOLOGY_001"]


def test_validate_clean_payload_yields_no_findings() -> None:
    payload = _load_input_fixture("shareholders_sum_over_100")
    payload["shareholders"][2]["share_pct"] = 5.0  # 60+35+5 = 100
    outcome = stages_m1.validate_stage_3_entities(
        payload, rule_pack=_stage_3_rule_pack()
    )
    assert outcome.findings == []
    assert outcome.blocking_findings == []


def test_validate_raises_value_error_on_missing_rule_in_pack() -> None:
    """Setup-level failure (T7 case #1): rule pack missing a required M1
    rule must raise ValueError — orchestrator surfaces this as stage
    failure, not as a finding.
    """

    # Force ENTITY_001 to fire (alias-set match) so the missing-rule lookup
    # triggers — entity check runs first; the validator must raise on any
    # missing required rule regardless of which check fires first.
    payload = _load_input_fixture("entity_catalytic_invest_finance")
    broken_pack = {"stage": "stage_3", "rules": []}  # no required M1 rules
    with pytest.raises(ValueError, match="not found in stage_3 rule pack"):
        stages_m1.validate_stage_3_entities(payload, rule_pack=broken_pack)


def test_validate_raises_value_error_on_invalid_severity_in_pack() -> None:
    payload = _load_input_fixture("entity_catalytic_invest_finance")
    bad_pack = {
        "stage": "stage_3",
        "rules": [
            {"id": "ENTITY_001", "severity": "bogus"},
            {"id": "NUMERIC_001", "severity": "high"},
            {"id": "METHODOLOGY_001", "severity": "high"},
        ],
    }
    with pytest.raises(ValueError, match="severity"):
        stages_m1.validate_stage_3_entities(payload, rule_pack=bad_pack)


# ── 4.1.D — m1_findings_to_issues helper ────────────────────────────────────


def test_m1_findings_to_issues_sets_source_and_family() -> None:
    outcome = stages_m1.M1ValidationOutcome(
        findings=[
            stages_m1.M1ValidationFinding(
                rule_id="ENTITY_001",
                severity="high",
                quote="x" * 12,
                issue="dup",
                suggested_fix="fix",
                blocking=True,
            ),
            stages_m1.M1ValidationFinding(
                rule_id="NUMERIC_001",
                severity="medium",
                quote="y" * 12,
                issue="sum off",
                suggested_fix="",
                blocking=False,
            ),
        ]
    )
    issues = stages_m1.m1_findings_to_issues(outcome)
    assert len(issues) == 2
    for issue in issues:
        assert issue.source == stages_review.ISSUE_SOURCE_M1_VALIDATOR
    assert issues[0].rule_family == "ENTITY"
    assert issues[1].rule_family == "NUMERIC"


def test_m1_findings_to_issues_includes_both_blocking_and_non_blocking() -> None:
    """Reporting layer takes all findings — gating already happened upstream
    in the orchestrator. T8: m1_findings_to_issues does NOT filter.
    """

    outcome = stages_m1.M1ValidationOutcome(
        findings=[
            stages_m1.M1ValidationFinding(
                rule_id="NUMERIC_001",
                severity="medium",
                quote="z" * 12,
                issue="non-blocking with disclaimer",
                suggested_fix="",
                blocking=False,
            ),
        ]
    )
    issues = stages_m1.m1_findings_to_issues(outcome)
    assert len(issues) == 1
    assert issues[0].severity == "medium"


# ── 4.1.E — feedback rendering ──────────────────────────────────────────────


def test_render_blocking_feedback_with_findings() -> None:
    outcome = stages_m1.M1ValidationOutcome(
        findings=[
            stages_m1.M1ValidationFinding(
                rule_id="NUMERIC_001",
                severity="high",
                quote="qq",
                issue="sum is 105",
                suggested_fix="fix the table",
                blocking=True,
            ),
        ]
    )
    msg = stages_m1.render_blocking_feedback(outcome)
    assert "NUMERIC_001" in msg
    assert "sum is 105" in msg
    assert "fix the table" in msg


def test_render_blocking_feedback_empty_when_clean() -> None:
    outcome = stages_m1.M1ValidationOutcome(findings=[])
    assert stages_m1.render_blocking_feedback(outcome) == ""


def test_render_blocking_feedback_skips_non_blocking() -> None:
    outcome = stages_m1.M1ValidationOutcome(
        findings=[
            stages_m1.M1ValidationFinding(
                rule_id="NUMERIC_001",
                severity="medium",
                quote="qq",
                issue="docs-only mismatch",
                suggested_fix="",
                blocking=False,
            ),
        ]
    )
    assert stages_m1.render_blocking_feedback(outcome) == ""


# ── Phase 4 / T8 — run_consistency_review precomputed_issues integration ────


def _make_m1_issue(rule_id: str, severity: str, quote: str, suggested: str = "") -> stages_review.ConsistencyIssue:
    return stages_review.ConsistencyIssue(
        rule_id=rule_id,
        rule_family=rule_id.split("_", 1)[0],
        severity=severity,
        quote=quote,
        issue=f"m1 narrative for {rule_id}",
        suggested_fix=suggested,
        source=stages_review.ISSUE_SOURCE_M1_VALIDATOR,
    )


def test_run_consistency_review_accepts_precomputed_issues(tmp_path: Path) -> None:
    """M1 issues passed via precomputed_issues land in the unified report
    with source="m1_validator" and the right severity.
    """

    fixture_md = (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(
        encoding="utf-8"
    )
    artifact_path = tmp_path / "art.md"
    artifact_path.write_text(fixture_md, encoding="utf-8")

    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    precomputed = [
        _make_m1_issue(
            "NUMERIC_001",
            "high",
            "shareholders[].share_pct sum = 105.00% (expected 100% ±0.5)",
            suggested="fix the table",
        ),
    ]

    # Stage 3 rule pack still has llm_check_prompt for NUMERIC_001 in
    # baseline (T3 is applied below); patch call_claude to return empty
    # so no extra LLM issues distort the assertion.
    fake_call = lambda prompt, **kwargs: _mock_claude_response([])
    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_3",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
            precomputed_issues=precomputed,
        )
    finally:
        stages_review.call_claude = original_call

    assert outcome.result is not None
    rule_ids = [i.rule_id for i in outcome.result.issues]
    assert "NUMERIC_001" in rule_ids
    m1_entries = [
        i for i in outcome.result.issues
        if i.source == stages_review.ISSUE_SOURCE_M1_VALIDATOR
    ]
    assert m1_entries, "M1-sourced issues missing from final report"
    assert outcome.has_high
    report = outcome.report_path.read_text(encoding="utf-8")
    assert "`m1_validator`" in report


def test_run_consistency_review_skip_when_all_empty(tmp_path: Path) -> None:
    """Stage 5 in baseline (no pattern_active, no llm_active rules) AND no
    precomputed_issues → skipped. Regression for T9 (lower half).
    """

    artifact_path = tmp_path / "f.md"
    artifact_path.write_text("# stage5 artifact\n\nsome metric: 42%", encoding="utf-8")
    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    outcome = stages_review.run_consistency_review(
        stage_id="stage_5",
        artifact_path=artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    assert outcome.skipped is True


def test_run_consistency_review_not_skipped_when_only_precomputed(
    tmp_path: Path,
) -> None:
    """T9 — even with an empty rule pack (Stage 5), supplying
    precomputed_issues must keep the review running so M1 findings reach
    the report. Without this guard a future M1-only stage would silently
    skip and discard its findings.
    """

    artifact_path = tmp_path / "f.md"
    artifact_path.write_text("# stage5 artifact\n\nsome metric: 42%", encoding="utf-8")
    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    args.review_stage_5 = True

    precomputed = [
        _make_m1_issue(
            "NUMERIC_001",
            "medium",
            "fake m1 finding from stage 5",
        )
    ]

    outcome = stages_review.run_consistency_review(
        stage_id="stage_5",
        artifact_path=artifact_path,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        precomputed_issues=precomputed,
    )
    assert outcome.skipped is False
    assert outcome.result is not None
    rule_ids = [i.rule_id for i in outcome.result.issues]
    assert "NUMERIC_001" in rule_ids
    assert outcome.report_path is not None
    assert outcome.report_path.exists()


def test_dedup_precedence_m1_wins_over_regex_and_llm() -> None:
    """When M1 + regex + LLM all flag the same (rule_id, normalized_quote),
    M1 must be the primary entry — its narrative and source survive.
    """

    quote = "shared verbatim phrase for the test"
    m1 = _make_m1_issue("NUMERIC_001", "high", quote, suggested="m1 fix")
    regex = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote=quote,
        issue="regex narrative",
        suggested_fix="",
        source=stages_review.ISSUE_SOURCE_REGEX,
    )
    llm = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote=quote,
        issue="llm narrative",
        suggested_fix="llm fix",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    # Pass in non-priority order to verify precedence is by rank, not by
    # arrival order.
    merged = stages_review.dedup_issues([regex, llm, m1])
    assert len(merged) == 1
    out = merged[0]
    assert out.source == stages_review.ISSUE_SOURCE_M1_VALIDATOR
    assert out.issue == "m1 narrative for NUMERIC_001"
    # m1 has a suggested_fix, so the primary's text is kept.
    assert out.suggested_fix == "m1 fix"


def test_dedup_m1_falls_back_to_llm_fix_when_m1_empty() -> None:
    quote = "another shared phrase"
    m1 = _make_m1_issue("ENTITY_001", "high", quote, suggested="")
    llm = stages_review.ConsistencyIssue(
        rule_id="ENTITY_001",
        rule_family="ENTITY",
        severity="high",
        quote=quote,
        issue="llm narrative",
        suggested_fix="llm helpful suggestion",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    merged = stages_review.dedup_issues([m1, llm])
    assert len(merged) == 1
    assert merged[0].source == stages_review.ISSUE_SOURCE_M1_VALIDATOR
    assert merged[0].suggested_fix == "llm helpful suggestion"


def test_sanity_report_renders_m1_validator_source(tmp_path: Path) -> None:
    """The H3 Source: line for an M1-issue must render `m1_validator`."""

    artifact_path = tmp_path / "art.md"
    artifact_path.write_text(
        (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    args = _make_review_args(tmp_path)
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    precomputed = [
        _make_m1_issue(
            "NUMERIC_001",
            "high",
            "shareholders[].share_pct sum = 105.00% (expected 100% ±0.5)",
        )
    ]

    fake_call = lambda prompt, **kwargs: _mock_claude_response([])
    original_call = stages_review.call_claude
    stages_review.call_claude = fake_call
    try:
        outcome = stages_review.run_consistency_review(
            stage_id="stage_3",
            artifact_path=artifact_path,
            args=args,
            logger=_silent_review_logger(),
            prompts_dir=PROMPTS_DIR,
            rule_packs_dir=RULE_PACKS_DIR,
            glossary_path=GLOSSARY_PATH,
            precomputed_issues=precomputed,
        )
    finally:
        stages_review.call_claude = original_call

    report = outcome.report_path.read_text(encoding="utf-8")
    assert "`m1_validator`" in report


# ── Phase 4 — Stage 3 orchestrator integration (mocked) ─────────────────────


import stages as stages_mod  # noqa: E402


def _phase4_payload(case: str) -> dict:
    return json.loads(
        (FIXTURES_DIR / f"{case}.input.json").read_text(encoding="utf-8")
    )


def _mock_3a_then_3b(case_payload: dict | None):
    """Build a call_claude mock that returns:
    - 3b markdown when the prompt mentions "Validated 3a JSON Payload";
    - 3a JSON otherwise.

    Pass ``case_payload=None`` to return non-JSON garbage (simulates an
    unrecoverable 3a failure).
    """

    def _mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            return "# Org Structure\n\nMocked Stage 3b output."
        if case_payload is None:
            return "this is not JSON"
        return "```json\n" + json.dumps(case_payload) + "\n```"

    return _mock


def test_stage_3_happy_path_returns_tuple_with_empty_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clean payload: stage_3_org_structure returns (Path, M1Outcome)
    with no findings, no retries, and a markdown artifact on disk.
    """

    args = argparse.Namespace(
        company="TestCo",
        parent_company=None,
        context=None,
        workdir=tmp_path,
        processing_dir=tmp_path / "_processing",
        rule_packs_dir=RULE_PACKS_DIR,
        language="en",
        quality="optimal",
        model=None,
        timeout=60,
        max_context_chars=stages_mod.MAX_CONTEXT_CHARS,
        chunk_size=stages_mod.CHUNK_SIZE,
        pass1_workers=1,
        debug=False,
    )
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "company.md").write_text("Some content", encoding="utf-8")

    payload = _phase4_payload("shareholders_sum_over_100")
    # Fix the sum so M1 has no blocking findings — 60 + 35 + 5 = 100.
    payload["shareholders"][2]["share_pct"] = 5.0
    mock = _mock_3a_then_3b(payload)

    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert isinstance(result, tuple) and len(result) == 2
    artifact_path, outcome = result
    assert artifact_path.exists()
    assert outcome.findings == []


def test_stage_3_blocking_finding_retries_then_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First 3a attempt returns a payload with NUMERIC sum mismatch
    (blocking high). Second attempt returns a clean payload. Stage
    succeeds; the orchestrator-visible outcome reflects the second
    attempt's findings (empty).
    """

    bad_payload = _phase4_payload("shareholders_sum_over_100")  # sum=105
    good_payload = dict(bad_payload)
    good_payload["shareholders"] = [
        dict(row) for row in bad_payload["shareholders"]
    ]
    good_payload["shareholders"][2]["share_pct"] = 5.0  # 60+35+5=100

    call_count = {"3a": 0, "3b": 0}

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            call_count["3b"] += 1
            return "# Org Structure\n\n3b mocked"
        call_count["3a"] += 1
        payload = bad_payload if call_count["3a"] == 1 else good_payload
        return "```json\n" + json.dumps(payload) + "\n```"

    args = argparse.Namespace(
        company="TestCo",
        parent_company=None,
        context=None,
        workdir=tmp_path,
        processing_dir=tmp_path / "_processing",
        rule_packs_dir=RULE_PACKS_DIR,
        language="en",
        quality="optimal",
        model=None,
        timeout=60,
        max_context_chars=stages_mod.MAX_CONTEXT_CHARS,
        chunk_size=stages_mod.CHUNK_SIZE,
        pass1_workers=1,
        debug=False,
    )
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "company.md").write_text("Some content", encoding="utf-8")

    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is not None
    assert call_count["3a"] == 2
    assert call_count["3b"] == 1
    _, outcome = result
    assert not outcome.blocking_findings


def test_stage_3_fails_without_artifact_after_retry_exhaustion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If 3a never produces a clean payload (always blocking sum
    mismatch), stage returns None — no artifact written, Stage 8a
    must NOT be invoked (T4/T12).
    """

    bad_payload = _phase4_payload("shareholders_sum_over_100")  # always blocking
    call_count = {"3a": 0, "3b": 0}

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            call_count["3b"] += 1
            return "# would be markdown"
        call_count["3a"] += 1
        return "```json\n" + json.dumps(bad_payload) + "\n```"

    args = argparse.Namespace(
        company="TestCo",
        parent_company=None,
        context=None,
        workdir=tmp_path,
        processing_dir=tmp_path / "_processing",
        rule_packs_dir=RULE_PACKS_DIR,
        language="en",
        quality="optimal",
        model=None,
        timeout=60,
        max_context_chars=stages_mod.MAX_CONTEXT_CHARS,
        chunk_size=stages_mod.CHUNK_SIZE,
        pass1_workers=1,
        debug=False,
    )
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "company.md").write_text("Some content", encoding="utf-8")

    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is None
    assert call_count["3a"] == stages_mod.MAX_STAGE_3A_RETRIES
    assert call_count["3b"] == 0
    # No artifact must be written.
    org_md = tmp_path / "Org Structure (Hypothesis) TestCo.md"
    assert not org_md.exists()


def test_stage_3_schema_failure_retry_then_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First 3a attempt returns garbage; second returns a valid clean
    payload. Stage succeeds.
    """

    good_payload = _phase4_payload("shareholders_sum_over_100")
    good_payload["shareholders"][2]["share_pct"] = 5.0  # 60+35+5=100

    call_count = {"3a": 0, "3b": 0}

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            call_count["3b"] += 1
            return "# Org Structure\n\n3b mocked"
        call_count["3a"] += 1
        if call_count["3a"] == 1:
            return "this is not JSON at all"
        return "```json\n" + json.dumps(good_payload) + "\n```"

    args = argparse.Namespace(
        company="TestCo",
        parent_company=None,
        context=None,
        workdir=tmp_path,
        processing_dir=tmp_path / "_processing",
        rule_packs_dir=RULE_PACKS_DIR,
        language="en",
        quality="optimal",
        model=None,
        timeout=60,
        max_context_chars=stages_mod.MAX_CONTEXT_CHARS,
        chunk_size=stages_mod.CHUNK_SIZE,
        pass1_workers=1,
        debug=False,
    )
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "company.md").write_text("Some content", encoding="utf-8")

    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is not None
    assert call_count["3a"] == 2
    assert call_count["3b"] == 1


# ── Phase 4.1.5 / T24 — 3a payload persistence ──────────────────────────────


def _stage_3_args(tmp_path: Path) -> argparse.Namespace:
    """Common Stage 3 Namespace builder for Phase 4.1.5 persistence tests."""

    args = argparse.Namespace(
        company="TestCo",
        parent_company=None,
        context=None,
        workdir=tmp_path,
        processing_dir=tmp_path / "_processing",
        rule_packs_dir=RULE_PACKS_DIR,
        language="en",
        quality="optimal",
        model=None,
        timeout=60,
        max_context_chars=stages_mod.MAX_CONTEXT_CHARS,
        chunk_size=stages_mod.CHUNK_SIZE,
        pass1_workers=1,
        debug=False,
    )
    args.processing_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "company.md").write_text("Some content", encoding="utf-8")
    return args


def test_stage_3_payload_persisted_on_happy_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4.1.5 / T24 — happy path: stage_3_payload.json contains the
    payload that fed 3b, failed_attempts/ is absent (or empty).
    """

    payload = _phase4_payload("shareholders_sum_over_100")
    payload["shareholders"][2]["share_pct"] = 5.0  # 60+35+5=100 → no findings

    args = _stage_3_args(tmp_path)
    monkeypatch.setattr(stages_mod, "call_claude", _mock_3a_then_3b(payload))
    monkeypatch.setattr(stages_mod, "call_claude_with_files", _mock_3a_then_3b(payload))
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is not None

    payload_path = args.processing_dir / "stage_3_payload.json"
    assert payload_path.exists()
    persisted = json.loads(payload_path.read_text(encoding="utf-8"))
    assert persisted == payload

    failed_dir = args.processing_dir / "stage_3_failed_attempts"
    assert not failed_dir.exists() or not any(failed_dir.iterdir())


def test_stage_3_failed_attempts_cleared_on_each_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4.1.5 / T24 — failed_attempts/ from a previous run is removed
    at the start of every Stage 3 run, even when this run succeeds.
    """

    args = _stage_3_args(tmp_path)
    stale_dir = args.processing_dir / "stage_3_failed_attempts"
    stale_dir.mkdir(parents=True, exist_ok=True)
    (stale_dir / "1.txt").write_text("stale unparseable", encoding="utf-8")
    (stale_dir / "2.json").write_text("{\"stale\": true}", encoding="utf-8")
    stale_payload = args.processing_dir / "stage_3_payload.json"
    stale_payload.write_text("{\"stale\": true}", encoding="utf-8")

    payload = _phase4_payload("shareholders_sum_over_100")
    payload["shareholders"][2]["share_pct"] = 5.0
    monkeypatch.setattr(stages_mod, "call_claude", _mock_3a_then_3b(payload))
    monkeypatch.setattr(stages_mod, "call_claude_with_files", _mock_3a_then_3b(payload))
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is not None

    assert not (stale_dir / "1.txt").exists()
    assert not (stale_dir / "2.json").exists()
    persisted = json.loads(stale_payload.read_text(encoding="utf-8"))
    assert persisted == payload


def test_stage_3_retry_to_success_clears_intermediate_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4.1.5 / T24 — first attempt schema-fails, second succeeds:
    payload is persisted; failed_attempts/ stays empty (intermediate
    failures of a successful run are NOT dumped, per T24).
    """

    good_payload = _phase4_payload("shareholders_sum_over_100")
    good_payload["shareholders"][2]["share_pct"] = 5.0

    call_count = {"3a": 0}

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            return "# Org Structure\n\n3b mocked"
        call_count["3a"] += 1
        if call_count["3a"] == 1:
            return "this is not JSON at all"
        return "```json\n" + json.dumps(good_payload) + "\n```"

    args = _stage_3_args(tmp_path)
    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is not None

    payload_path = args.processing_dir / "stage_3_payload.json"
    assert payload_path.exists()
    assert json.loads(payload_path.read_text(encoding="utf-8")) == good_payload

    failed_dir = args.processing_dir / "stage_3_failed_attempts"
    assert not failed_dir.exists() or not any(failed_dir.iterdir())


def test_stage_3_retry_exhaust_unparseable_dumps_txt_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4.1.5 / T24 — both attempts return unparseable garbage; on
    exhaust, failed_attempts/ contains 2 .txt files, stage_3_payload.json
    is absent (deleted at run start, never rewritten).
    """

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            return "# would-be markdown"
        return "this is not JSON at all"

    args = _stage_3_args(tmp_path)
    payload_path = args.processing_dir / "stage_3_payload.json"
    payload_path.write_text("{\"stale\": true}", encoding="utf-8")

    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is None
    assert not payload_path.exists()

    failed_dir = args.processing_dir / "stage_3_failed_attempts"
    assert failed_dir.is_dir()
    files = sorted(p.name for p in failed_dir.iterdir())
    assert files == ["1.txt", "2.txt"]
    for fname in files:
        assert (failed_dir / fname).read_text(encoding="utf-8") == "this is not JSON at all"


def test_stage_3_retry_exhaust_m1_blocking_dumps_findings_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4.1.5 / T24 — both attempts produce schema-valid payloads
    with blocking M1 findings (NUMERIC sum mismatch). On exhaust,
    failed_attempts/ contains for each attempt: {n}.json + {n}.findings.json.
    """

    bad_payload = _phase4_payload("shareholders_sum_over_100")  # sum=105 → blocking

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            return "# would-be markdown"
        return "```json\n" + json.dumps(bad_payload) + "\n```"

    args = _stage_3_args(tmp_path)
    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is None

    failed_dir = args.processing_dir / "stage_3_failed_attempts"
    assert failed_dir.is_dir()
    names = sorted(p.name for p in failed_dir.iterdir())
    assert names == ["1.findings.json", "1.json", "2.findings.json", "2.json"]

    for n in (1, 2):
        persisted = json.loads((failed_dir / f"{n}.json").read_text(encoding="utf-8"))
        assert persisted == bad_payload
        findings = json.loads((failed_dir / f"{n}.findings.json").read_text(encoding="utf-8"))
        assert isinstance(findings, list) and findings
        assert any(f["rule_id"] == "NUMERIC_001" and f["blocking"] for f in findings)

    payload_path = args.processing_dir / "stage_3_payload.json"
    assert not payload_path.exists()


def test_stage_3_retry_exhaust_schema_violation_dumps_json_with_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4.1.5 / T24 — schema-violating but parseable JSON: each
    failed attempt is persisted as {n}.json + {n}.schema_errors.txt.
    """

    bad_payload = {"entities": [], "shareholders": []}  # missing executives, ...

    def mock(prompt: str, *a, **kw) -> str:
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            return "# would-be markdown"
        return "```json\n" + json.dumps(bad_payload) + "\n```"

    args = _stage_3_args(tmp_path)
    monkeypatch.setattr(stages_mod, "call_claude", mock)
    monkeypatch.setattr(stages_mod, "call_claude_with_files", mock)
    monkeypatch.setattr(stages_mod, "estimate_text_size", lambda files: 100)

    result = stages_mod.stage_3_org_structure(args, _silent_review_logger(), PROMPTS_DIR)
    assert result is None

    failed_dir = args.processing_dir / "stage_3_failed_attempts"
    names = sorted(p.name for p in failed_dir.iterdir())
    assert names == [
        "1.json", "1.schema_errors.txt",
        "2.json", "2.schema_errors.txt",
    ]
    for n in (1, 2):
        persisted = json.loads((failed_dir / f"{n}.json").read_text(encoding="utf-8"))
        assert persisted == bad_payload
        errors_text = (failed_dir / f"{n}.schema_errors.txt").read_text(encoding="utf-8")
        assert errors_text.strip(), "schema_errors.txt must not be empty"


# ── Phase 5 / T25 — post_patch_status field + Sanity Report rendering ──────

import time  # noqa: E402

import stages_patch  # noqa: E402


def _phase5_review_args(
    workdir: Path, *, language: str = "en", apply_patches: bool = False
) -> argparse.Namespace:
    """Args namespace expected by run_consistency_patcher + verification chain.

    Mirrors orchestrator.parse_args output (only the fields Stage 8b reads).
    """

    pd = workdir / "_processing"
    pd.mkdir(parents=True, exist_ok=True)
    return argparse.Namespace(
        workdir=workdir,
        processing_dir=pd,
        language=language,
        quality="optimal",
        model=None,
        timeout=60,
        no_consistency_review=False,
        strict_consistency=False,
        accept_high_severity=False,
        review_stage_5=False,
        apply_patches=apply_patches,
    )


def _phase5_make_result(
    issues: list[stages_review.ConsistencyIssue],
) -> stages_review.ReviewResult:
    counts = {sev: 0 for sev in stages_review.ALLOWED_SEVERITIES}
    for issue in issues:
        counts[issue.severity] = counts.get(issue.severity, 0) + 1
    return stages_review.ReviewResult(
        issues=issues,
        counts=counts,
        cache_key="phase5testkey0000",
        cache_hit=False,
    )


def test_phase5_t25_consistency_issue_default_status_is_none() -> None:
    """T25 — `post_patch_status` defaults to None so every pre-Phase-5
    construction site keeps working unchanged.
    """

    issue = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote="**Итого: 105%**",
        issue="sum mismatch",
        suggested_fix="sum should be 100%",
    )
    assert issue.post_patch_status is None


def test_phase5_t25_render_omits_status_when_none(tmp_path: Path) -> None:
    """T25 — when no Stage 8b status is set, the rendered report contains
    no `**Status:**` line (backward-compatible with Phase 2-4 reports).
    """

    artifact = tmp_path / "art.md"
    artifact.write_text("body", encoding="utf-8")
    result = _phase5_make_result([
        stages_review.ConsistencyIssue(
            rule_id="UNKNOWN_SPECIFICITY_001",
            rule_family="UNKNOWN_SPECIFICITY",
            severity="medium",
            quote="prose-quote-with-numbers",
            issue="contradicts public/private claim",
            suggested_fix="split the prose",
        ),
    ])
    rendered = stages_review.render_sanity_report(
        stage_id="stage_3",
        artifact_path=artifact,
        result=result,
        language="en",
    )
    assert "**Status:**" not in rendered
    assert "`UNKNOWN_SPECIFICITY_001`" in rendered


def test_phase5_t25_render_each_status_variant(tmp_path: Path) -> None:
    """T25 — every value in ALLOWED_POST_PATCH_STATUSES surfaces a
    distinct Status line. `resolved` is relocated into a separate
    `## Resolved by patch` section at the end of the report.
    """

    artifact = tmp_path / "art.md"
    artifact.write_text("body", encoding="utf-8")

    def _mk(rid: str, status: str | None) -> stages_review.ConsistencyIssue:
        return stages_review.ConsistencyIssue(
            rule_id=rid,
            rule_family=rid.split("_")[0],
            severity="high",
            quote=f"quote for {rid} long enough",
            issue="x",
            suggested_fix="y",
            source=stages_review.ISSUE_SOURCE_LLM,
            post_patch_status=status,
        )

    issues = [
        _mk("ENTITY_001", stages_review.POST_PATCH_STATUS_RESOLVED),
        _mk("NUMERIC_001", stages_review.POST_PATCH_STATUS_MARKDOWN_ANNOTATED),
        _mk(
            "METHODOLOGY_001",
            f"{stages_review.POST_PATCH_STATUS_PATCH_REJECTED}: regression",
        ),
        _mk("UNKNOWN_SPECIFICITY_001", stages_review.POST_PATCH_STATUS_SKIPPED),
    ]
    rendered = stages_review.render_sanity_report(
        stage_id="stage_3",
        artifact_path=artifact,
        result=_phase5_make_result(issues),
        language="en",
    )
    # Section ordering — main "Issues" first, then "Resolved by patch".
    assert rendered.index("## Issues") < rendered.index("## Resolved by patch")
    # Each status surfaces a distinct marker.
    assert "✅ resolved (Stage 8b)" in rendered
    assert "⚠️ markdown_annotated" in rendered
    assert "❌ patch_rejected (regression)" in rendered
    assert "⏸ patch available but skipped (--review-only)" in rendered
    # Resolved is NOT under the Issues heading.
    issues_section = rendered.split("## Resolved by patch", 1)[0]
    assert "✅ resolved" not in issues_section


def test_phase5_t25_dedup_preserves_post_patch_status() -> None:
    """T25 — `dedup_issues` keeps the primary's `post_patch_status`,
    falling back to the secondary's so the field never disappears in
    a dedup collision.
    """

    primary = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote="duplicate quote 12345",
        issue="x",
        suggested_fix="y",
        source=stages_review.ISSUE_SOURCE_M1_VALIDATOR,
        post_patch_status=stages_review.POST_PATCH_STATUS_MARKDOWN_ANNOTATED,
    )
    secondary = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote="duplicate quote 12345",
        issue="x",
        suggested_fix="y",
        source=stages_review.ISSUE_SOURCE_LLM,
        post_patch_status=None,
    )
    merged = stages_review.dedup_issues([primary, secondary])
    assert len(merged) == 1
    assert merged[0].post_patch_status == stages_review.POST_PATCH_STATUS_MARKDOWN_ANNOTATED


def test_phase5_t25_cached_stage_8a_payload_loads_without_post_patch_status() -> None:
    """T25 backward-compat — Stage 8a cache payloads from Phase 2-4 store
    raw LLM issue dicts (no `post_patch_status` field). `_coerce_issues`
    must continue to build valid ConsistencyIssue objects from them.
    """

    rule_pack, _ = stages_review.load_rule_pack("stage_3", RULE_PACKS_DIR)
    artifact = "verbatim quote present in artifact" * 3
    raw_issues = [
        {
            "rule_id": "UNKNOWN_SPECIFICITY_001",
            "severity": "medium",
            "quote": "verbatim quote present in artifact",
            "issue": "x",
            "suggested_fix": "y",
            # NOTE: no post_patch_status key — legacy cache shape.
        }
    ]
    coerced = stages_review._coerce_issues(
        raw_issues,
        artifact=artifact,
        rule_pack=rule_pack,
        logger=_silent_review_logger(),
    )
    assert len(coerced) == 1
    assert coerced[0].post_patch_status is None


# ── Phase 5 / T21 — route classification table ──────────────────────────────


def _phase5_issue(
    *,
    rule_id: str,
    source: str,
    suggested_fix: str = "fix",
    severity: str = "high",
) -> stages_review.ConsistencyIssue:
    return stages_review.ConsistencyIssue(
        rule_id=rule_id,
        rule_family=rule_id.split("_")[0],
        severity=severity,
        quote="anchor line for routing test 123456",
        issue="x",
        suggested_fix=suggested_fix,
        source=source,
    )


def test_phase5_t21_route_m1_numeric_only() -> None:
    """T21 — M1 NUMERIC_001 goes to the m1_markdown_note route; M1
    ENTITY_001 / METHODOLOGY_001 do NOT (PR-1 leaves them report-only,
    PR-2 may add an m1_json_patch route).
    """

    assert (
        stages_patch.classify_route(
            _phase5_issue(rule_id="NUMERIC_001", source=stages_review.ISSUE_SOURCE_M1_VALIDATOR)
        )
        == stages_patch.PATCH_ROUTE_M1_MARKDOWN_NOTE
    )
    assert (
        stages_patch.classify_route(
            _phase5_issue(rule_id="ENTITY_001", source=stages_review.ISSUE_SOURCE_M1_VALIDATOR)
        )
        is None
    )
    assert (
        stages_patch.classify_route(
            _phase5_issue(
                rule_id="METHODOLOGY_001", source=stages_review.ISSUE_SOURCE_M1_VALIDATOR
            )
        )
        is None
    )


def test_phase5_t21_route_llm_requires_suggested_fix() -> None:
    """T21 — LLM source routes only when `suggested_fix` is non-empty."""

    assert (
        stages_patch.classify_route(
            _phase5_issue(
                rule_id="METHODOLOGY_001", source=stages_review.ISSUE_SOURCE_LLM
            )
        )
        == stages_patch.PATCH_ROUTE_LLM_SUGGESTED_PATCH
    )
    assert (
        stages_patch.classify_route(
            _phase5_issue(
                rule_id="METHODOLOGY_001",
                source=stages_review.ISSUE_SOURCE_LLM,
                suggested_fix="   ",
            )
        )
        is None
    )


def test_phase5_t21_route_regex_requires_suggested_fix() -> None:
    """T21 — Regex source routes only when `suggested_fix` is non-empty
    (regex without an LLM-supplied fix skips per T13)."""

    assert (
        stages_patch.classify_route(
            _phase5_issue(
                rule_id="AUTHORITY_001", source=stages_review.ISSUE_SOURCE_REGEX
            )
        )
        == stages_patch.PATCH_ROUTE_REGEX_MARKDOWN_PATCH
    )
    assert (
        stages_patch.classify_route(
            _phase5_issue(
                rule_id="AUTHORITY_001",
                source=stages_review.ISSUE_SOURCE_REGEX,
                suggested_fix="",
            )
        )
        is None
    )


# ── Phase 5 / T38 — case templates: review-only flow ────────────────────────


def _phase5_methodology_artifact() -> str:
    """T38 — METHODOLOGY semantic dup mini-fixture (close to the МТС /
    Точка Банк calibration case)."""

    return (
        "# Org Structure (Hypothesis) — fragment\n\n"
        "## 2. Org units\n\n"
        "- Департамент банковской стратегии — Иванов И. И.\n"
        "- Департамент стратегии банковского бизнеса — состав не раскрыт\n"
    )


def _phase5_unknown_artifact() -> str:
    """T38 — UNKNOWN_SPECIFICITY prose-contradiction fixture."""

    return (
        "# Strategy (Hypothesis)\n\n"
        "Состав совета директоров полностью непубличен. "
        "В нём 9 членов, из них 5 независимых директоров.\n"
    )


def _phase5_entity_artifact() -> str:
    """T38 — ENTITY slash-merged row fixture (OZON-like)."""

    return (
        "| Юр.лицо | Доля |\n"
        "|---|---|\n"
        "| Ozon Fintech / Ozon Bank | 100% |\n"
    )


def test_phase5_t38_methodology_template_review_only(tmp_path: Path) -> None:
    """T38 — METHODOLOGY semantic dup (LLM source) emits an inline
    blockquote annotation under the anchor in review-only mode. The
    artifact is left untouched.
    """

    artifact = tmp_path / "art.md"
    body = _phase5_methodology_artifact()
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="Департамент стратегии банковского бизнеса — состав не раскрыт",
        issue="оргблок упомянут в обеих категориях",
        suggested_fix=(
            "Этот оргблок упомянут в обеих категориях "
            "(named_leader / unnamed_leader) под близкими названиями — "
            "verify источник и при необходимости объедините вручную."
        ),
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    result = _phase5_make_result([issue])
    args = _phase5_review_args(tmp_path, language="ru")

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=result,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    assert outcome.status == "review_only"
    assert len(outcome.decisions) == 1
    assert outcome.decisions[0].route == stages_patch.PATCH_ROUTE_LLM_SUGGESTED_PATCH
    assert outcome.decisions[0].status == stages_review.POST_PATCH_STATUS_SKIPPED
    # Artifact body unchanged (review-only).
    assert artifact.read_text(encoding="utf-8") == body
    # Patch Diff was written next to the artifact.
    diff_path = outcome.patch_diff_path
    assert diff_path is not None
    assert diff_path.exists()
    diff_text = diff_path.read_text(encoding="utf-8")
    assert "## llm_suggested_patch" in diff_text
    assert "```diff" in diff_text
    assert "Департамент стратегии" in diff_text
    # Sanity Report was re-rendered with skipped status.
    sanity_text = (
        stages_review._sanity_report_path(artifact)
    ).read_text(encoding="utf-8")
    assert "⏸ патч доступен, но пропущен (--review-only)" in sanity_text


def test_phase5_t38_unknown_specificity_template_review_only(tmp_path: Path) -> None:
    """T38 — UNKNOWN_SPECIFICITY prose-contradiction template lands as
    an LLM-route annotation under the matched prose line."""

    artifact = tmp_path / "strategy.md"
    body = _phase5_unknown_artifact()
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="UNKNOWN_SPECIFICITY_001",
        rule_family="UNKNOWN_SPECIFICITY",
        severity="medium",
        quote=(
            "Состав совета директоров полностью непубличен. "
            "В нём 9 членов, из них 5 независимых директоров."
        ),
        issue="prose contradiction",
        suggested_fix=(
            "Разделите утверждение о публичности и конкретные числа; "
            "пометьте числа как [INFERRED]."
        ),
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    result = _phase5_make_result([issue])
    args = _phase5_review_args(tmp_path, language="ru")

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=result,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    assert outcome.status == "review_only"
    assert outcome.decisions[0].route == stages_patch.PATCH_ROUTE_LLM_SUGGESTED_PATCH
    assert "[INFERRED]" in outcome.decisions[0].new_segment


def test_phase5_t38_entity_template_review_only(tmp_path: Path) -> None:
    """T38 — ENTITY slash-merged row template (LLM source) annotates
    the offending table row."""

    artifact = tmp_path / "org.md"
    body = _phase5_entity_artifact()
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="ENTITY_001",
        rule_family="ENTITY",
        severity="high",
        quote="| Ozon Fintech / Ozon Bank | 100% |",
        issue="two entities collapsed into one row",
        suggested_fix=(
            "Возможно слияние двух юрлиц в одной строке — рекомендуется "
            "разбить на отдельные rows (Ozon Fintech и Ozon Bank)."
        ),
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    result = _phase5_make_result([issue])
    args = _phase5_review_args(tmp_path, language="ru")

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=result,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    assert outcome.status == "review_only"
    assert outcome.decisions[0].route == stages_patch.PATCH_ROUTE_LLM_SUGGESTED_PATCH
    assert "Ozon Fintech и Ozon Bank" in outcome.decisions[0].new_segment


def test_phase5_review_only_no_routable_issues(tmp_path: Path) -> None:
    """Stage 8b on a review_result with no routable issues writes a
    placeholder Patch Diff so the artifact set remains stable across
    runs and operators can diff Patch Diff.md over time.
    """

    artifact = tmp_path / "art.md"
    artifact.write_text("body without findings\n", encoding="utf-8")
    # M1 ENTITY_001 — not routable in PR-1 (PR-2 territory).
    issue = stages_review.ConsistencyIssue(
        rule_id="ENTITY_001",
        rule_family="ENTITY",
        severity="high",
        quote="body without findings",
        issue="x",
        suggested_fix="y",
        source=stages_review.ISSUE_SOURCE_M1_VALIDATOR,
    )
    result = _phase5_make_result([issue])
    args = _phase5_review_args(tmp_path)

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=result,
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    assert outcome.status == "no_routable_issues"
    assert outcome.patch_diff_path.exists()
    diff_text = outcome.patch_diff_path.read_text(encoding="utf-8")
    assert "no routable issues" in diff_text.lower()


# ── Phase 5 / T22 — transactional apply chain (markdown-only short variant) ─


def _phase5_passing_review_response(*args, **kwargs) -> str:
    """call_claude stub used by the post-patch Stage 8a re-review: emits
    an empty issues array so the verification chain treats the patched
    artifact as regression-free.
    """

    return "```json\n[]\n```"


def test_phase5_t22_apply_writes_annotation_and_marks_status(
    tmp_path: Path,
) -> None:
    """T22 — `--apply-patches` mode inserts the annotation, snapshots
    the original, runs verification (Stage 8a re-review returns []),
    leaves the patched artifact on disk, and marks the corresponding
    issue with `markdown_annotated` in the rewritten Sanity Report.
    """

    artifact = tmp_path / "art.md"
    body = _phase5_methodology_artifact()
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="Департамент стратегии банковского бизнеса — состав не раскрыт",
        issue="dup",
        suggested_fix="Этот оргблок упомянут в обеих категориях — verify источник.",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    args = _phase5_review_args(tmp_path, language="ru", apply_patches=True)

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_phase5_passing_review_response,
    )
    assert outcome.status == "applied"
    assert outcome.decisions[0].status == stages_review.POST_PATCH_STATUS_MARKDOWN_ANNOTATED
    # Annotation visible in the on-disk artifact.
    patched_body = artifact.read_text(encoding="utf-8")
    assert "⚠️ Этот оргблок" in patched_body
    # Snapshot dir was created and retained.
    assert outcome.snapshot_dir is not None and outcome.snapshot_dir.exists()
    # Sanity Report shows markdown_annotated.
    sanity_text = stages_review._sanity_report_path(artifact).read_text(encoding="utf-8")
    assert "⚠️ markdown_annotated" in sanity_text


def _phase5_regression_review_response(*args, **kwargs) -> str:
    """call_claude stub for the verification chain that returns a NEW
    high-severity LLM finding (rule pack has AUTHORITY_001 as
    high-severity LLM-active on stage_6, used here for stage_3 with
    METHODOLOGY_001 high). Anything that survives `_coerce_issues` and
    bumps the high-count triggers rollback.
    """

    return (
        "```json\n"
        '[\n'
        '  {"rule_id": "METHODOLOGY_001", "severity": "medium",'
        ' "quote": "Департамент банковской стратегии — Иванов И. И.",'
        ' "issue": "fresh regression introduced by patcher",'
        ' "suggested_fix": "x"}\n'
        ']\n'
        "```"
    )


def test_phase5_t22_apply_rolls_back_on_regression(tmp_path: Path) -> None:
    """T22 — when verification surfaces NEW high-severity issues that
    weren't in the original baseline, the chain rolls back: original
    artifact restored, every decision marked `patch_rejected` with a
    reason recorded in both Sanity Report and Patch Diff.
    """

    # Choose a stage where METHODOLOGY_001 is high-severity so the
    # regression check (high-count grew) fires. Stage 3's METHODOLOGY_001
    # is `medium` in the pack — pick stage_6 ruleset by using a rule
    # the pack rates as high. NUMERIC_001 on stage_3 is non-LLM-active
    # so it won't survive `_coerce_issues`. The safest path: use a
    # rule that exists and is LLM-active on stage_3 with high severity
    # (UNKNOWN_SPECIFICITY_001 is medium too). We resort to monkey-
    # patching `_count_by_severity` is intrusive — instead reuse the
    # already-engineered guard by raising the regression count via a
    # patched original_high baseline of 0 and forcing the re-review
    # to surface a `high` for any rule the rule pack rates `high`.
    artifact = tmp_path / "art.md"
    body = _phase5_methodology_artifact()
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="Департамент стратегии банковского бизнеса — состав не раскрыт",
        issue="dup",
        suggested_fix="Этот оргблок упомянут в обеих категориях — verify.",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    args = _phase5_review_args(tmp_path, language="ru", apply_patches=True)
    original_body_bytes = artifact.read_bytes()

    # call_claude returns an ENTITY_001 with quote that exists in the
    # patched artifact; ENTITY_001 on stage_3 is LLM-active with severity
    # `high`, so it bumps the high-count and triggers rollback.
    def _entity_high(*a, **kw) -> str:
        return (
            "```json\n"
            '[\n'
            '  {"rule_id": "ENTITY_001", "severity": "high",'
            ' "quote": "Департамент банковской стратегии — Иванов И. И.",'
            ' "issue": "fresh", "suggested_fix": "x"}\n'
            ']\n'
            "```"
        )

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_entity_high,
    )
    assert outcome.status == "applied_with_rejections"
    assert all(
        d.status == stages_review.POST_PATCH_STATUS_PATCH_REJECTED
        for d in outcome.decisions
    )
    # Original artifact restored verbatim (snapshot rollback).
    assert artifact.read_bytes() == original_body_bytes
    # Sanity Report carries patch_rejected status with reason.
    sanity_text = stages_review._sanity_report_path(artifact).read_text(encoding="utf-8")
    assert "❌ patch_rejected" in sanity_text


# ── Phase 5 / T22 — snapshot lifecycle ──────────────────────────────────────


def test_phase5_t22_snapshot_lifecycle_keeps_last_5_and_drops_aged(
    tmp_path: Path,
) -> None:
    """T22 — snapshot lifecycle: at most 5 latest snapshots survive AND
    anything older than 24h is dropped, regardless of count.
    """

    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir()
    root = stages_patch._snapshots_root(processing_dir)
    root.mkdir(parents=True)

    # Create 7 snapshot dirs with monotonically increasing mtimes.
    now = time.time()
    snaps: list[Path] = []
    for i in range(7):
        d = root / f"20260101_00000{i}_{i:08x}"
        d.mkdir()
        (d / "marker.txt").write_text(str(i), encoding="utf-8")
        # mtime: 0..6 = fresh, but the first two are also "aged" via
        # a backdated mtime (> 24h old). The lifecycle must drop them
        # via BOTH the count cap AND the age cap.
        if i < 2:
            mt = now - 48 * 3600
        else:
            mt = now - (7 - i)
        import os as _os
        _os.utime(d, (mt, mt))
        snaps.append(d)

    stages_patch._cleanup_snapshots(processing_dir, logger=_silent_review_logger())
    surviving = sorted(p.name for p in root.iterdir() if p.is_dir())
    # Indexes 2..6 should survive (5 of them, all fresh).
    expected_surviving = sorted(snaps[i].name for i in range(2, 7))
    assert surviving == expected_surviving


def test_phase5_clean_snapshots_drops_root(tmp_path: Path) -> None:
    """`--clean` path (called as `clean_snapshots`) removes the entire
    snapshots root regardless of age or count.
    """

    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir()
    root = stages_patch._snapshots_root(processing_dir)
    root.mkdir()
    (root / "snap1").mkdir()
    (root / "snap1" / "x.txt").write_text("x", encoding="utf-8")
    stages_patch.clean_snapshots(processing_dir)
    assert not root.exists()


# ── Phase 5 / review-pass-1 fixes — route-specific anchor + status + diff ──


def test_phase5_review1_m1_numeric_anchors_on_total_row(tmp_path: Path) -> None:
    """Review finding (high): M1 NUMERIC_001 quote is synthetic JSON-space
    text and is NEVER a substring of the rendered markdown. The route
    must anchor on the misleading **Итого** / Total row instead — that
    is what T20 prescribes ("inline note рядом с shareholder таблицей").
    """

    artifact = tmp_path / "shareholders.md"
    body = (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8")
    artifact.write_text(body, encoding="utf-8")

    # Realistic M1 NUMERIC_001 quote (matches stages_m1.py:746).
    m1_quote = (
        "shareholders[].share_pct sum = 105.00% "
        "(expected 100% ±0.5)"
    )
    issue = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote=m1_quote,
        issue="sum of shareholders share_pct ≠ 100% (got 105.00%)",
        suggested_fix="сумма долей = 105.00%, требует ручной проверки",
        source=stages_review.ISSUE_SOURCE_M1_VALIDATOR,
    )
    args = _phase5_review_args(tmp_path, language="ru")

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    assert outcome.status == "review_only"
    assert len(outcome.decisions) == 1
    d = outcome.decisions[0]
    assert d.route == stages_patch.PATCH_ROUTE_M1_MARKDOWN_NOTE
    # The anchor must have landed: not a quote-anchor-not-located reject.
    assert d.status == stages_review.POST_PATCH_STATUS_SKIPPED, (
        f"expected skipped, got status={d.status!r} reason={d.reason!r}"
    )
    # Anchor row is the "Итого" total line.
    assert "Итого" in d.old_segment
    assert "сумма долей = 105.00%" in d.new_segment


def test_phase5_review1_m1_numeric_no_total_row_rejects_cleanly(
    tmp_path: Path,
) -> None:
    """Edge case for the new anchor: artifacts without an Итого/Total
    row produce a clean ``patch_rejected`` (in apply mode) or skipped
    (review-only) — the decision is recorded with a usable reason
    instead of silently swallowing the M1 finding.
    """

    artifact = tmp_path / "no_total.md"
    artifact.write_text(
        "# fragment\n\nplain prose with no summary row anywhere\n",
        encoding="utf-8",
    )
    issue = stages_review.ConsistencyIssue(
        rule_id="NUMERIC_001",
        rule_family="NUMERIC",
        severity="high",
        quote="shareholders[].share_pct sum = 95.00% (expected 100% ±0.5)",
        issue="sum mismatch",
        suggested_fix="сумма долей = 95.00%",
        source=stages_review.ISSUE_SOURCE_M1_VALIDATOR,
    )
    args = _phase5_review_args(tmp_path, language="ru")
    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
    )
    # Review-only: degraded to skipped with reason recorded.
    assert outcome.status == "review_only"
    d = outcome.decisions[0]
    assert d.status == stages_review.POST_PATCH_STATUS_SKIPPED
    assert d.reason == "quote anchor not located"


def test_phase5_review1_apply_with_all_rejected_returns_with_rejections(
    tmp_path: Path,
) -> None:
    """Review finding (medium): apply mode must NOT return
    ``status="applied"`` when every routable decision failed to anchor.
    The orchestrator logs "patch(es) applied" off that status, so the
    summary line would be wrong.

    Reproduction: an LLM-route issue whose quote is not in the artifact.
    The classifier picks the route, the anchor fails, the decision is
    pre-flagged as patch_rejected (apply mode), the verification chain
    runs against the untouched artifact and passes — and the outer
    status must be ``applied_with_rejections``, not ``applied``.
    """

    artifact = tmp_path / "art.md"
    artifact.write_text("# clean fragment\n\nbody without the quote.\n", encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="non-existent quote text never appearing in the artifact body",
        issue="dup",
        suggested_fix="annotate",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    args = _phase5_review_args(tmp_path, language="en", apply_patches=True)

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_phase5_passing_review_response,
    )
    assert outcome.status == "applied_with_rejections", (
        f"expected applied_with_rejections, got {outcome.status!r}"
    )
    assert all(
        d.status == stages_review.POST_PATCH_STATUS_PATCH_REJECTED
        for d in outcome.decisions
    )


def test_phase5_review1_idempotent_apply_renders_noop_diff(
    tmp_path: Path,
) -> None:
    """Review finding (medium): a second apply run against an already-
    annotated artifact must produce equal old/new segments so the Patch
    Diff renderer surfaces "no-op" rather than a misleading insertion.
    """

    artifact = tmp_path / "art.md"
    body = _phase5_methodology_artifact()
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="Департамент стратегии банковского бизнеса — состав не раскрыт",
        issue="dup",
        suggested_fix="Этот оргблок упомянут в обеих категориях — verify.",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    args = _phase5_review_args(tmp_path, language="ru", apply_patches=True)
    # First apply: writes the annotation.
    first = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_phase5_passing_review_response,
    )
    assert first.status == "applied"
    body_after_first = artifact.read_text(encoding="utf-8")
    # Second apply: should be a no-op against the already-patched body.
    second = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_phase5_passing_review_response,
    )
    # No additional annotation injected — the file is byte-identical.
    assert artifact.read_text(encoding="utf-8") == body_after_first
    d = second.decisions[0]
    # Equal segments → Patch Diff renderer marks "no-op".
    assert d.old_segment == d.new_segment
    diff_text = second.patch_diff_path.read_text(encoding="utf-8")
    assert "no-op: annotation already present at anchor" in diff_text


def test_phase5_review1_apply_patches_in_run_args_fields() -> None:
    """Review finding (low): every CLI flag that changes artifacts must
    appear in core_support._RUN_ARGS_FIELDS so it lands in the
    reproducibility record (`_processing/run_args.json`).
    """

    import core_support  # noqa: E402

    assert "apply_patches" in core_support._RUN_ARGS_FIELDS


# ── Phase 5 / T44 — apply-mode calibration: citation pre/post comparison ───


def test_phase5_t44_apply_tolerates_preexisting_citation_issues(
    tmp_path: Path,
) -> None:
    """T44 — Phase 5 apply-mode calibration on the OZON prod artifact
    surfaced a false-positive rollback: ``validate_citation_artifact``
    flagged 12 footnote-metadata problems that were ALREADY PRESENT
    pre-patch (typical Stage 3 output), but the absolute-tolerance check
    treated them as a regression and rolled back every annotation.

    The fix is a pre/post set comparison — only NEW citation issues
    introduced by the patcher trigger rollback. Pre-existing Stage 3
    data-quality issues are upstream and out of scope for Stage 8b.

    Reproduction: an artifact with a footnote missing its markdown
    filename (canonical pre-existing Stage 3 problem) + an LLM-route
    annotation. The chain must succeed, marking the issue as
    ``markdown_annotated`` rather than rolling back to ``patch_rejected``.
    """

    artifact = tmp_path / "art.md"
    body = (
        "# fragment\n\n"
        "Утверждение требует уточнения. [^1]\n\n"
        "[^1]: только пояснительный текст без файла-источника.\n"
    )
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="Утверждение требует уточнения. [^1]",
        issue="dup",
        suggested_fix="Verify source manually.",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    args = _phase5_review_args(tmp_path, language="ru", apply_patches=True)

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_phase5_passing_review_response,
    )
    assert outcome.status == "applied", (
        f"expected applied (pre-existing citation problems must not roll "
        f"back), got {outcome.status!r}; decisions={outcome.decisions}"
    )
    assert outcome.decisions[0].status == stages_review.POST_PATCH_STATUS_MARKDOWN_ANNOTATED
    # Annotation visible on disk.
    assert "Verify source manually" in artifact.read_text(encoding="utf-8")


def test_phase5_t44_apply_rolls_back_on_patcher_introduced_citation_issue(
    tmp_path: Path,
) -> None:
    """T44 — the pre/post comparison still rolls back when the patcher
    ACTUALLY introduces a NEW citation problem. Constructed via an LLM
    ``suggested_fix`` that contains a stray ``[^99]`` orphan footnote
    reference; the inserted annotation creates a footnote ref that has
    no matching definition — exactly the regression class the citation
    check should keep catching.
    """

    artifact = tmp_path / "art.md"
    body = (
        "# fragment\n\n"
        "Утверждение требует уточнения. [^1]\n\n"
        "[^1]: `file.md`, стр. 1.\n"
    )
    artifact.write_text(body, encoding="utf-8")
    issue = stages_review.ConsistencyIssue(
        rule_id="METHODOLOGY_001",
        rule_family="METHODOLOGY",
        severity="medium",
        quote="Утверждение требует уточнения. [^1]",
        issue="dup",
        # Stray [^99] footnote ref injected by a hypothetical LLM —
        # patcher cannot tell it's bogus pre-apply, but the citation
        # check catches it post-apply (orphan reference).
        suggested_fix="Verify source manually — see [^99] for details.",
        source=stages_review.ISSUE_SOURCE_LLM,
    )
    args = _phase5_review_args(tmp_path, language="ru", apply_patches=True)
    original_bytes = artifact.read_bytes()

    outcome = stages_patch.run_consistency_patcher(
        stage_id="stage_3",
        artifact_path=artifact,
        review_result=_phase5_make_result([issue]),
        args=args,
        logger=_silent_review_logger(),
        prompts_dir=PROMPTS_DIR,
        rule_packs_dir=RULE_PACKS_DIR,
        glossary_path=GLOSSARY_PATH,
        call_claude_fn=_phase5_passing_review_response,
    )
    assert outcome.status == "applied_with_rejections"
    d = outcome.decisions[0]
    assert d.status == stages_review.POST_PATCH_STATUS_PATCH_REJECTED
    assert "citation_regression" in d.reason
    assert "[^99]" in d.reason or "99" in d.reason
    # Snapshot rollback: artifact byte-identical to pre-apply.
    assert artifact.read_bytes() == original_bytes
