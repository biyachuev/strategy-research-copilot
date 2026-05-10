"""Phase-1 sanity-checks for the consistency-guard regression fixtures.

Реальный ревьюер (Stage 8a, Phase 2) ещё не реализован — здесь только
проверяется, что фикстуры в tests/fixtures/consistency/ парсятся, имеют
парный .md + .expected.json и валидную структуру expected-файла.
В Phase 2 эти же фикстуры станут regression-набором для review_artifact().
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "consistency"
RULE_PACKS_DIR = PROJECT_ROOT / "rule_packs"
GLOSSARY_PATH = PROJECT_ROOT / "prompts" / "_glossary_authorities.md"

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
