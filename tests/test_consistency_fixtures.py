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
    ("shareholders_sum_over_100", "stage_3"),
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
    """

    artifact_path = tmp_path / "fragment.md"
    artifact_path.write_text(
        (FIXTURES_DIR / "shareholders_sum_over_100.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    fake_issues = [
        # Real verbatim quote — must be kept.
        {
            "rule_id": "NUMERIC_001",
            "severity": "high",
            "quote": "**Итого** | **105%** |",
            "issue": "real",
            "suggested_fix": "fix",
        },
        # Hallucinated quote — must be dropped.
        {
            "rule_id": "NUMERIC_001",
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
