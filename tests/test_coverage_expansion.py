import json
import logging
from pathlib import Path

import pytest

from conftest import core_mod, pdf_mod, src2, stage_mod


def _valid_stage4_profile(name: str) -> str:
    section_body = (f"{name} profile detail. " * 40).strip()
    return "\n\n".join(
        [
            "### General Information",
            section_body,
            "### Education",
            section_body,
            "### Career Path",
            section_body,
            "### Key Areas of Responsibility",
            section_body,
            "### Strategic Goals and Vision",
            section_body,
            "### Signals from Public Statements (what they value)",
            section_body,
            "### Questions You Can Ask",
            section_body,
            "### Public Materials",
            section_body,
        ]
    )


def test_call_claude_retries_retryable_error_then_parses_stream_json(monkeypatch, silent_logger):
    calls = []
    sleeps = []

    class FakeResult:
        def __init__(self, returncode, stdout=b"", stderr=b""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        if len(calls) == 1:
            return FakeResult(1, stderr=b"rate limit exceeded")
        event = {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Hello "},
                    {"type": "text", "text": "world"},
                ]
            },
        }
        return FakeResult(0, stdout=(json.dumps(event) + "\n").encode("utf-8"))

    monkeypatch.setattr(core_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(core_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(core_mod.time, "sleep", lambda seconds: sleeps.append(seconds))

    result = core_mod.call_claude(
        "prompt text",
        logger=silent_logger,
        allowed_tools=["WebSearch"],
        extra_allowed_dirs=[Path("."), Path(".")],
        effort="medium",
    )

    assert result == "Hello world"
    assert len(calls) == 2
    assert sleeps == [30]
    assert calls[0][0].count("--allowed-tools") == 1
    assert calls[0][0].count("--add-dir") == 1


def test_call_claude_returns_none_when_binary_missing(monkeypatch, silent_logger):
    monkeypatch.setattr(core_mod.shutil, "which", lambda name: None)

    assert core_mod.call_claude("prompt", logger=silent_logger) is None


def test_call_claude_with_files_builds_traceable_prompt(tmp_path, monkeypatch, silent_logger):
    source = tmp_path / "source.md"
    source.write_text("hello", encoding="utf-8")
    captured = {}

    def fake_call(prompt, model, timeout, logger, allowed_tools=None, extra_allowed_dirs=None, effort="high"):
        captured["prompt"] = prompt
        captured["model"] = model
        captured["timeout"] = timeout
        captured["allowed_tools"] = allowed_tools
        captured["extra_allowed_dirs"] = extra_allowed_dirs
        captured["effort"] = effort
        return "ok"

    monkeypatch.setattr(core_mod, "call_claude", fake_call)

    result = core_mod.call_claude_with_files(
        "Base prompt",
        [source],
        model="sonnet",
        timeout=12,
        logger=silent_logger,
        allowed_tools=["WebFetch"],
        effort="low",
    )

    assert result == "ok"
    assert "Base prompt" in captured["prompt"]
    assert "`source.md`" in captured["prompt"]
    assert str(source) in captured["prompt"]
    assert captured["allowed_tools"] == ["WebFetch"]
    assert captured["extra_allowed_dirs"] == [source.parent]
    assert captured["effort"] == "low"


def test_save_original_pages_deduplicates_urls_and_skips_failed_fetches(tmp_path, monkeypatch):
    monkeypatch.setattr(core_mod, "requests", object())
    monkeypatch.setattr(core_mod, "trafilatura", object())

    fetched = []

    def fake_fetch(url, **kwargs):
        fetched.append(url)
        if url.endswith("/good"):
            return "Extracted text " * 20
        return None

    monkeypatch.setattr(core_mod, "fetch_url_text", fake_fetch)

    logger = logging.getLogger("save_original_pages_test")
    logger.handlers = []
    logger.addHandler(logging.NullHandler())

    article_text = """
    Source A: https://example.com/good
    Source A duplicate: https://example.com/good
    Source B: https://example.com/bad
    """

    core_mod.save_original_pages(article_text, tmp_path, 3, logger)

    saved = sorted(tmp_path.glob("*.md"))
    assert fetched == ["https://example.com/good", "https://example.com/bad"]
    assert len(saved) == 1
    assert saved[0].name.startswith("03-01")
    assert "[Source](https://example.com/good)" in saved[0].read_text(encoding="utf-8")


def test_save_completed_stage_recovers_from_corrupt_existing_json(tmp_path):
    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    state_file = processing_dir / "completed_stages.json"
    state_file.write_text("{broken", encoding="utf-8")

    core_mod.save_completed_stage(4, processing_dir)

    assert json.loads(state_file.read_text(encoding="utf-8")) == {"4": True}


def test_stage4_people_profiles_retries_without_web_and_saves_profiles(
    tmp_path, monkeypatch, make_args, silent_logger
):
    org_file = tmp_path / "Org Structure (Hypothesis) TestCo.md"
    org_file.write_text(
        "CEO Jane Roe\nCFO John Poe\nCOO Mary Major\nCTO Alan Smith\nCMO Nina Lane\n",
        encoding="utf-8",
    )
    (tmp_path / "leadership_notes.md").write_text(
        "Jane Roe leads strategy. John Poe runs finance. Mary Major manages operations.",
        encoding="utf-8",
    )

    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "stage_4_people_profiles.md").write_text(
        (
            "Select people for {company} from {org_structure_path}\n"
            "# Stage 4b:\n"
            "Profile {name} ({position}) at {company}.\n"
            "{context}\n"
            "{web_search_instruction}\n"
            "{language_instruction}\n"
        ),
        encoding="utf-8",
    )

    selection = [
        {"name": "Jane Roe", "position": "CEO"},
        {"name": "John Poe", "position": "CFO"},
        {"name": "Mary Major", "position": "COO"},
        {"name": "Alan Smith", "position": "CTO"},
        {"name": "Nina Lane", "position": "CMO"},
    ]
    calls = []

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        calls.append({"prompt": prompt, "files": [p.name for p in file_paths], "tools": kwargs.get("allowed_tools")})
        if "Select people" in prompt:
            return json.dumps(selection)
        if "Jane Roe" in prompt and "Do not use web search" not in prompt:
            return "too short"
        for person in selection:
            if person["name"] in prompt:
                return _valid_stage4_profile(person["name"])
        raise AssertionError("unexpected prompt")

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)

    args = make_args(tmp_path)
    args.skip_search = False
    args.stage4_workers = 1  # sequential for deterministic test

    result = stage_mod.stage_4_people_profiles(args, silent_logger, prompts_dir)

    assert result is not None
    assert len(result) == 5
    assert (tmp_path / "Materials" / "People" / "Jane Roe.md").exists()
    # Jane Roe has <3 targeted local files, so web search is escalated.
    assert any("Jane Roe" in call["prompt"] and call["tools"] == ["WebSearch", "WebFetch"] for call in calls)
    # After web search fails (too short), retries without web.
    assert any("Jane Roe" in call["prompt"] and call["tools"] is None for call in calls)


def test_stage_4_escalates_to_web_when_few_local_files(
    tmp_path, monkeypatch, make_args, silent_logger
):
    """Web search should only be used when a person has fewer than min_local_files targeted files."""
    org_file = tmp_path / "Org Structure (Hypothesis) TestCo.md"
    org_file.write_text(
        "CEO Jane Roe\nCFO John Poe\nCOO Mary Major\nCTO Bob Smith\nCMO Nina Lane\n",
        encoding="utf-8",
    )
    # Create enough targeted files for Bob Smith (3+), but not for Jane Roe.
    for i in range(3):
        (tmp_path / f"bob_doc_{i}.md").write_text(f"Bob Smith mentioned here {i}", encoding="utf-8")

    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "stage_4_people_profiles.md").write_text(
        (
            "Select people for {company} from {org_structure_path}\n"
            "# Stage 4b:\n"
            "Profile {name} ({position}) at {company}.\n"
            "{context}\n"
            "{web_search_instruction}\n"
            "{language_instruction}\n"
        ),
        encoding="utf-8",
    )

    selection = [
        {"name": "Jane Roe", "position": "CEO"},
        {"name": "John Poe", "position": "CFO"},
        {"name": "Mary Major", "position": "COO"},
        {"name": "Bob Smith", "position": "CTO"},
        {"name": "Nina Lane", "position": "CMO"},
    ]
    calls = []

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        calls.append({"prompt": prompt, "tools": kwargs.get("allowed_tools")})
        if "Select people" in prompt:
            return json.dumps(selection)
        for person in selection:
            if person["name"] in prompt:
                return _valid_stage4_profile(person["name"])
        raise AssertionError("unexpected prompt")

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)

    args = make_args(tmp_path)
    args.skip_search = False
    args.stage4_workers = 1

    result = stage_mod.stage_4_people_profiles(args, silent_logger, prompts_dir)

    assert result is not None
    # Jane Roe: only org_file targeted (1 file) → web search escalated
    jane_calls = [c for c in calls if "Jane Roe" in c.get("prompt", "") and "Select people" not in c["prompt"]]
    assert any(c["tools"] == ["WebSearch", "WebFetch"] for c in jane_calls)
    # Bob Smith: org_file + 3 bob_doc files (4 files >= 3) → no web search
    bob_calls = [c for c in calls if "Bob Smith" in c.get("prompt", "") and "Select people" not in c["prompt"]]
    assert all(c["tools"] is None for c in bob_calls)


def test_stage_4_parallel_profiles(
    tmp_path, monkeypatch, make_args, silent_logger
):
    """Stage 4 should produce identical results when running with parallel workers."""
    org_file = tmp_path / "Org Structure (Hypothesis) TestCo.md"
    org_file.write_text(
        "CEO Alice\nCFO Bob\nCTO Carol\nCOO Dave\nCMO Eve\n",
        encoding="utf-8",
    )

    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "stage_4_people_profiles.md").write_text(
        (
            "Select people for {company} from {org_structure_path}\n"
            "# Stage 4b:\n"
            "Profile {name} ({position}) at {company}.\n"
            "{context}\n"
            "{web_search_instruction}\n"
            "{language_instruction}\n"
        ),
        encoding="utf-8",
    )

    selection = [
        {"name": "Alice", "position": "CEO"},
        {"name": "Bob", "position": "CFO"},
        {"name": "Carol", "position": "CTO"},
        {"name": "Dave", "position": "COO"},
        {"name": "Eve", "position": "CMO"},
    ]

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        if "Select people" in prompt:
            return json.dumps(selection)
        for person in selection:
            if person["name"] in prompt:
                return _valid_stage4_profile(person["name"])
        raise AssertionError("unexpected prompt")

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)

    args = make_args(tmp_path)
    args.skip_search = True
    args.stage4_workers = 2

    result = stage_mod.stage_4_people_profiles(args, silent_logger, prompts_dir)

    assert result is not None
    assert len(result) == 5
    result_names = sorted(p.stem for p in result)
    assert result_names == ["Alice", "Bob", "Carol", "Dave", "Eve"]


# ── F3: strip_llm_conversational_wrappers (Stage 5/6 output hygiene) ──────────


def test_strip_wrappers_ru_leading_preamble_with_permission_request():
    raw = (
        "Читаю все исходные файлы параллельно, чтобы собрать фактическую базу. "
        "Читаю все ключевые файлы параллельно. Все ключевые файлы прочитаны. "
        "Генерирую полный стратегический документ. Напишу файл напрямую. "
        "Для записи файла требуется ваше разрешение. Вот полный стратегический "
        "документ — пожалуйста, одобрите запись или я выведу его в чат:\n"
        "\n---\n\n"
        "# Стратегия Точка Банк: реконструкция\n\n"
        "## 1. Winning Aspiration\n\n"
        "Точка строит цифровую экосистему МСБ.[^1]\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert cleaned.startswith("# Стратегия Точка Банк: реконструкция"), cleaned[:80]
    assert "Читаю все исходные файлы" not in cleaned
    assert "Для записи файла требуется" not in cleaned


def test_strip_wrappers_en_leading_preamble_with_here_is_the_document():
    raw = (
        "I'll read all the source files in parallel to find the evidence "
        "needed for the footnotes. Now I'll read all the article source "
        "files to verify line numbers and content for the footnotes. "
        "I've now read all 13 source files. Let me verify the exact line "
        "counts before composing the corrected document.\n\n"
        "Here is the full document below:\n\n"
        "---\n\n"
        "# Strategy of UserGate — Playing to Win\n\n"
        "## 1. Winning Aspiration\n\n"
        "Some content.[^1]\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert cleaned.startswith("# Strategy of UserGate — Playing to Win"), cleaned[:80]
    assert "I'll read all the source files" not in cleaned
    assert "Here is the full document" not in cleaned


def test_strip_wrappers_outer_markdown_code_fence():
    raw = (
        "I'll read all 23 source files in parallel.\n\n"
        "```markdown\n"
        "Синтезирую все извлечённые данные в финальный документ.\n\n"
        "# Facts and Figures: X5 Group\n\n"
        "## 1. Общие финансовые показатели\n\n"
        "- Выручка: 3,912 млрд руб.[^1]\n"
        "```\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert cleaned.startswith("# Facts and Figures: X5 Group"), cleaned[:80]
    assert "```markdown" not in cleaned
    # No stranded closing fence either.
    assert "```" not in cleaned.rstrip()
    assert "Синтезирую все извлечённые данные" not in cleaned
    assert "I'll read all 23 source files" not in cleaned


def test_strip_wrappers_clean_document_unchanged():
    raw = (
        "# Strategy of TestCo\n\n"
        "## 1. Winning Aspiration\n\n"
        "TestCo aims to dominate the market.[^1]\n\n"
        "## 2. Where to Play\n\n"
        "Focus on B2B SaaS.[^2]\n\n"
        "[^1]: `src1.md`, p. 1\n"
        "[^2]: `src2.md`, p. 5\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    # Compare modulo trailing-newline normalization.
    assert cleaned.rstrip() == raw.rstrip(), (
        "Clean documents must pass through unchanged"
    )


def test_strip_wrappers_trailing_permission_note_removed():
    raw = (
        "# Стратегия Точка Банк\n\n"
        "## 1. Winning Aspiration\n\n"
        "Контент стратегии.[^1]\n\n"
        "[^1]: `src.md`, стр. 1\n\n"
        "---\n\n"
        "_Документ сгенерирован на основе 20 публичных источников. "
        "Аналитическая гипотеза, не подтверждённая компанией._\n\n"
        "---\n\n"
        "Документ готов. Одобрите запись файла в "
        "`Runs/Точка Банк/Strategy (Hypothesis) Точка Банк.md`, и он будет "
        "сохранён. Структура: 5 основных разделов Play to Win.\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    # Conversational paragraph removed.
    assert "Одобрите запись файла" not in cleaned
    assert "Документ готов" not in cleaned
    # Italic legitimate closing note preserved.
    assert "_Документ сгенерирован на основе 20 публичных источников" in cleaned
    # Footnote definition preserved.
    assert "[^1]: `src.md`, стр. 1" in cleaned


def test_strip_wrappers_preserves_legitimate_business_use_of_keywords():
    """Words like 'разрешение' or 'одобрение' can appear in business content
    (regulatory approval, license permission). The strict 'одобрите запись'
    phrase is what signals self-referential file-write narration; standalone
    keywords must not trigger trailing-strip.
    """
    raw = (
        "# Strategy\n\n"
        "## Regulatory context\n\n"
        "Компания должна получить разрешение регулятора на новый продукт. "
        "Сейчас идёт процесс одобрения акционерами.[^1]\n\n"
        "[^1]: `regulatory.md`, стр. 12\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert "разрешение регулятора" in cleaned, (
        "Legitimate use of 'разрешение' must not be stripped"
    )
    assert "одобрения акционерами" in cleaned


def test_strip_wrappers_outer_fence_plus_trailing_permission_note():
    """Edge case: outer ```markdown ... ``` fence wraps the body AND there is
    a trailing conversational note after the closing fence. The trailing pass
    removes the conversational note and the now-stranded closing fence, but
    that leaves the opening fence as an orphan at the top. The orphan-opener
    pass must remove it so the canonical artifact isn't left half-wrapped.
    """
    raw = (
        "```markdown\n"
        "# Doc\n"
        "\n"
        "Body\n"
        "```\n"
        "\n"
        "Документ готов. Одобрите запись файла.\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert "```" not in cleaned, (
        f"No fences should remain — orphan opener must be stripped. Got: {cleaned!r}"
    )
    assert "Одобрите запись файла" not in cleaned
    assert cleaned.startswith("# Doc"), cleaned[:50]
    assert "Body" in cleaned


def test_strip_wrappers_preserves_inner_code_block_when_outer_unbalanced():
    """If the document contains a legitimate inner code block (e.g. ```python),
    the orphan-opener pass must NOT strip the outer opening fence even when the
    document looks unbalanced after trailing strip — destroying data is worse
    than leaving a half-wrapped doc that the operator can clean manually.
    """
    raw = (
        "```markdown\n"
        "# Doc\n"
        "\n"
        "```python\n"
        "print('hi')\n"
        "```\n"
        "\n"
        "Body\n"
        "```\n"
        "\n"
        "Документ готов. Одобрите запись файла.\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    # Conversational note still stripped.
    assert "Одобрите запись файла" not in cleaned
    # Inner code block preserved (conservative: opener kept rather than risk
    # destroying the inner fence pair).
    assert "```python" in cleaned
    assert "print('hi')" in cleaned


def test_strip_wrappers_stranded_closing_fence_only():
    raw = (
        "# Strategy\n\n"
        "## Content\n\n"
        "Some content.[^1]\n\n"
        "[^1]: src, p. 1\n\n"
        "```\n"
    )
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert "```" not in cleaned, "Stranded closing fence must be stripped"
    assert "[^1]: src, p. 1" in cleaned


def test_strip_wrappers_empty_and_no_h1_safe():
    assert core_mod.strip_llm_conversational_wrappers("") == ""
    # No H1 anywhere → safe-by-default, return as-is.
    raw = "Just some plain text without any heading.\n"
    cleaned = core_mod.strip_llm_conversational_wrappers(raw)
    assert "Just some plain text" in cleaned


def test_orchestrator_continues_when_optional_stage_4_fails(
    tmp_path, monkeypatch, make_args, capsys
):
    """Stage 4 is opt-in via --enable-stage-4. Its failure must not abort the
    pipeline — Stage 5/6 still produce the final Strategy artifact (T48
    robust-completion mode). Resume state must NOT mark Stage 4 complete.
    """
    args = make_args(tmp_path)
    args.enable_stage_4 = True
    args.from_stage = 4
    args.skip_research = True
    args.skip_search = True
    args.debug = False
    args.research_only = False
    args.auto_delete_profiles = False
    args.clean = False

    # Pre-mark stages 1-3 as completed so the loop fast-forwards to Stage 4.
    (args.processing_dir / "completed_stages.json").write_text(
        '{"1": true, "2": true, "3": true}', encoding="utf-8"
    )

    calls = {"s4": 0, "s5": 0, "s6": 0, "s7": 0, "save_completed": []}

    def _fake_stage_4(*a, **k):
        calls["s4"] += 1
        return None  # the failure under test

    def _fake_stage_5(args_, logger, prompts_dir):
        calls["s5"] += 1
        return tmp_path / "Facts and Figures.md"

    def _fake_stage_6(args_, logger, prompts_dir):
        calls["s6"] += 1
        return tmp_path / "Strategy.md"

    def _fake_stage_7(args_, logger):
        calls["s7"] += 1
        return tmp_path / "Confidence.md"

    def _fake_save_completed(stage, processing_dir):
        calls["save_completed"].append(stage)

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **k: None)
    monkeypatch.setattr(src2, "write_run_args", lambda *a, **k: None)
    monkeypatch.setattr(src2, "update_run_manifest", lambda *a, **k: None)
    monkeypatch.setattr(src2, "save_completed_stage", _fake_save_completed)
    monkeypatch.setattr(src2, "stage_4_people_profiles", _fake_stage_4)
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", _fake_stage_5)
    monkeypatch.setattr(src2, "stage_6_generate_strategy", _fake_stage_6)
    monkeypatch.setattr(src2, "stage_7_confidence", _fake_stage_7)
    monkeypatch.setattr(src2, "_run_stage_8a_review", lambda **kw: None)

    # main() builds its own logger with propagate=False and a stdout handler,
    # so capture stdout to verify the warning surfaces to the operator.
    src2.main()  # must NOT raise SystemExit
    stdout = capsys.readouterr().out

    assert calls["s4"] == 1, "Stage 4 must be attempted (--enable-stage-4 + from_stage=4)"
    assert calls["s5"] == 1, "Stage 5 must run even when Stage 4 returns None"
    assert calls["s6"] == 1, "Stage 6 must run even when Stage 4 returns None"
    assert calls["s7"] == 1, "Stage 7 must run even when Stage 4 returns None"
    assert 4 not in calls["save_completed"], (
        "Stage 4 must NOT be marked completed on failure; subsequent runs should "
        "be free to retry profile generation."
    )
    assert "WARNING: Stage 4 failed" in stdout, (
        "Operator must see a WARNING (not an error/abort) when Stage 4 fails. "
        f"stdout was:\n{stdout}"
    )
    assert "ERROR: Stage 4 failed" not in stdout, (
        "Stage 4 failure must not be logged as ERROR (no abort under T48)."
    )


def test_stage5_facts_and_figures_converts_src_tags_and_saves_output(
    tmp_path, monkeypatch, make_args, silent_logger
):
    source = tmp_path / "source.md"
    source.write_text("Revenue source material", encoding="utf-8")
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "stage_5_facts_figures.md").write_text("{company}", encoding="utf-8")

    result_text = "# Facts\n\n" + ("Revenue increased significantly. " * 10) + "[SRC: source.md, page 1]"

    monkeypatch.setattr(stage_mod, "_two_pass_or_direct", lambda *a, **kw: result_text)

    args = make_args(tmp_path)
    result = stage_mod.stage_5_facts_and_figures(args, silent_logger, prompts_dir)

    assert result is not None
    saved = result.read_text(encoding="utf-8")
    assert "[^1]" in saved
    assert "`source.md`, page 1" in saved


def test_stage6_generate_strategy_converts_src_tags_and_requires_evidence(
    tmp_path, monkeypatch, make_args, silent_logger
):
    source = tmp_path / "strategy_source.md"
    source.write_text("Strategy source material", encoding="utf-8")
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "stage_6_strategy_generation.md").write_text("{company}", encoding="utf-8")

    result_text = (
        "# Strategy\n\n## Winning Aspiration\n\n"
        + ("The company will win in enterprise software. " * 20)
        + "[SRC: strategy_source.md, page 2, DIRECT]\n"
    )

    monkeypatch.setattr(stage_mod, "_two_pass_or_direct", lambda *a, **kw: result_text)

    args = make_args(tmp_path)
    result = stage_mod.stage_6_generate_strategy(args, silent_logger, prompts_dir)

    assert result is not None
    saved = result.read_text(encoding="utf-8")
    assert "[DECLARED]" in saved
    assert "`strategy_source.md`, page 2" in saved


def test_stage7_confidence_generates_report_and_json(tmp_path, make_args, silent_logger):
    strategy = tmp_path / "Strategy (Hypothesis) TestCo.md"
    strategy.write_text(
        (
            "# Strategy\n\n"
            "## Winning Aspiration\n\n"
            "Expand in enterprise.[^1]\n\n"
            "## Risks\n\n"
            "Execution risk remains.[^2]\n\n"
            "[^1]: [DECLARED] `official_strategy.md`, page 4\n"
            "[^2]: [INFERRED] `press_coverage.md`, page 8\n"
        ),
        encoding="utf-8",
    )
    (tmp_path / "sources.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "filename": "official_strategy.md",
                        "source_tier": 1,
                        "document_type": "strategic_doc",
                        "domain": "example.com",
                        "published_year": 2025,
                    },
                    {
                        "filename": "press_coverage.md",
                        "source_tier": 4,
                        "document_type": "secondary",
                        "domain": "press.example.com",
                        "published_year": 2019,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    args = make_args(tmp_path)
    result = stage_mod.stage_7_confidence(args, silent_logger)

    assert result is not None
    report = result.read_text(encoding="utf-8")
    payload = json.loads(result.with_suffix(".json").read_text(encoding="utf-8"))
    assert "Positive Drivers" in report
    assert "Negative Drivers" in report
    assert "Weakly Supported Sections" in report
    assert payload["sections"]["winning_aspiration"]["score"] > 0
    assert payload["sections"]["risks"]["score"] < 50


def test_parse_strategy_citations_score_confidence_and_format_report():
    strategy_text = (
        "# Strategy\n\n"
        "## Winning Aspiration\n\n"
        "Grow internationally.[^1]\n\n"
        "## Capabilities\n\n"
        "Need better tooling.\n\n"
        "## Risks\n\n"
        "Competition is rising.[^2]\n\n"
        "[^1]: [DECLARED] `official.md`, page 3\n"
        "[^2]: [INFERRED] `press.md`, page 7\n"
    )
    parsed = core_mod.parse_strategy_citations(strategy_text)
    scores = core_mod.score_confidence(
        parsed,
        {
            "files": [
                {
                    "filename": "official.md",
                    "source_tier": 1,
                    "document_type": "strategic_doc",
                    "domain": "official.example",
                    "published_year": 2025,
                },
                {
                    "filename": "press.md",
                    "source_tier": 4,
                    "document_type": "secondary",
                    "domain": "press.example",
                    "published_year": 2019,
                },
            ]
        },
        current_year=2026,
    )
    report = core_mod.format_confidence_report(scores, "TestCo")

    assert parsed["sections"]["winning_aspiration"]["footnotes"] == [1]
    assert parsed["sections"]["capabilities"]["footnotes"] == []
    assert scores["sections"]["winning_aspiration"]["score"] > scores["sections"]["risks"]["score"]
    assert "winning_aspiration" in "".join(scores["positive_drivers"])
    assert "capabilities" not in scores["weakly_supported"]
    assert any("capabilities: no citations at all" in item for item in scores["negative_drivers"])
    assert "risks" in scores["weakly_supported"]
    assert "## Positive Drivers" in report
    assert "## Negative Drivers" in report
    assert "## Weakly Supported Sections" in report


# ── New tests: bug fixes & coverage expansion ──────────────────────────────


def test_call_claude_passes_effort_low(monkeypatch, silent_logger):
    """--effort low must be explicitly included in the CLI command."""
    calls = []

    class FakeResult:
        def __init__(self, returncode, stdout=b"", stderr=b""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        event = {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "response text"}]},
        }
        return FakeResult(0, stdout=(json.dumps(event) + "\n").encode())

    monkeypatch.setattr(core_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(core_mod.subprocess, "run", fake_run)

    core_mod.call_claude("prompt", effort="low", logger=silent_logger)

    cmd = calls[0]
    assert "--effort" in cmd
    idx = cmd.index("--effort")
    assert cmd[idx + 1] == "low"


def test_call_claude_passes_effort_high(monkeypatch, silent_logger):
    """--effort high must also be passed (regression guard)."""
    calls = []

    class FakeResult:
        def __init__(self, returncode, stdout=b"", stderr=b""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        event = {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "response text"}]},
        }
        return FakeResult(0, stdout=(json.dumps(event) + "\n").encode())

    monkeypatch.setattr(core_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(core_mod.subprocess, "run", fake_run)

    core_mod.call_claude("prompt", effort="high", logger=silent_logger)

    cmd = calls[0]
    assert "--effort" in cmd
    idx = cmd.index("--effort")
    assert cmd[idx + 1] == "high"


def test_convert_pdf_uses_pdf_conversion_timeout(tmp_path, monkeypatch, silent_logger):
    """convert_pdf() must use PDF_CONVERSION_TIMEOUT, not a hardcoded value."""
    pdf_path = tmp_path / "test.pdf"
    pdf_path.write_text("fake pdf", encoding="utf-8")
    converter = tmp_path / "pdf_to_md_claude.py"
    converter.write_text("# fake converter", encoding="utf-8")

    captured_timeouts = []

    class FakeResult:
        def __init__(self):
            self.returncode = 1
            self.stdout = b""
            self.stderr = b"error"

    def fake_run(cmd, **kwargs):
        captured_timeouts.append(kwargs.get("timeout"))
        return FakeResult()

    monkeypatch.setattr(core_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(core_mod, "PDF_CONVERSION_TIMEOUT", 42)

    core_mod.convert_pdf(pdf_path, silent_logger, pdf_converter=converter)

    assert captured_timeouts == [42]


def test_chunk_text_blocks_oversized_finds_boundary():
    """When a single block exceeds max_chars, it should break at a sentence boundary."""
    # Build a block with a SRC tag placed right at the cutoff point
    filler = "This is a sentence. " * 50  # 1000 chars
    src_tag = "[SRC: strategy.md, page 5, DIRECT]"
    block = filler + src_tag + " More text after the tag."
    max_chars = len(filler) + 10  # Cut point falls inside the SRC tag

    chunks = core_mod.chunk_text_blocks([block], max_chars=max_chars)

    assert len(chunks) == 1
    first_chunk = chunks[0]
    # Should NOT cut inside the [SRC:] tag — should land on the preceding ". "
    assert "[SRC:" not in first_chunk
    assert first_chunk.endswith(".")
    assert len(first_chunk) <= max_chars


def test_chunk_text_blocks_oversized_falls_back_when_no_boundary():
    """When no sentence boundary exists, fall back to hard truncation."""
    block = "x" * 500  # no spaces, no punctuation, no newlines
    chunks = core_mod.chunk_text_blocks([block], max_chars=200)

    assert len(chunks) == 1
    assert len(chunks[0]) <= 200


def test_postprocess_citations_language_english():
    """When language='en', stub text and header should be English."""
    logger = logging.getLogger("test_pp_lang_en")
    logger.handlers = [logging.NullHandler()]

    text = "Fact[^1] and more[^2]\n\n[^1]: [DECLARED] `file.md`, page 5"
    result = stage_mod._postprocess_citations(text, logger, language="en")
    assert "[^2]: source not specified" in result
    assert "## Sources" in result


def test_postprocess_citations_language_russian():
    """When language='ru', stub text and header should be Russian."""
    logger = logging.getLogger("test_pp_lang_ru")
    logger.handlers = [logging.NullHandler()]

    text = "Fact[^1] and more[^2]\n\n[^1]: [DECLARED] `file.md`, стр. 5"
    result = stage_mod._postprocess_citations(text, logger, language="ru")
    assert "[^2]: источник не указан" in result
    assert "## Источники" in result


def test_postprocess_citations_src_tags_use_language_header():
    """When converting [SRC:] tags, the Sources header should respect language."""
    logger = logging.getLogger("test_pp_src_lang")
    logger.handlers = [logging.NullHandler()]

    text = "Claim [SRC: report.md, page 3, DIRECT]"

    result_en = stage_mod._postprocess_citations(text, logger, language="en")
    assert "## Sources" in result_en

    result_ru = stage_mod._postprocess_citations(text, logger, language="ru")
    assert "## Источники" in result_ru


def test_postprocess_citations_mixed_footnotes_and_src_tags():
    """When text has both proper [^N] footnotes and leftover [SRC:] tags,
    new footnotes should start numbering after existing ones."""
    logger = logging.getLogger("test_pp_mixed")
    logger.handlers = [logging.NullHandler()]

    text = (
        "Existing fact[^1] and new claim [SRC: new_source.md, page 3, DIRECT]\n\n"
        "[^1]: [DECLARED] `old_source.md`, page 1"
    )
    result = stage_mod._postprocess_citations(text, logger)

    # Original footnote preserved
    assert "[^1]: [DECLARED] `old_source.md`, page 1" in result
    # New footnote should be [^2] (next after existing [^1])
    assert "[^2]" in result
    assert "`new_source.md`" in result
    assert "[DECLARED]" in result.split("[^2]")[1]  # the new footnote has DECLARED
    assert "[SRC:" not in result


def test_validate_citation_artifact_missing_evidence_only():
    """When require_evidence=True, footnotes missing evidence markers should fail."""
    text = "Claim[^1]\n\n[^1]: `report.md`, page 5"
    ok, issues = core_mod.validate_citation_artifact(text, require_evidence=True)
    assert ok is False
    assert any("missing an evidence marker" in i for i in issues)
    # Location IS present — should not be flagged
    assert not any("missing page/slide/line location" in i for i in issues)


def test_validate_citation_artifact_missing_location_only():
    """When require_location=True, footnotes missing location should fail."""
    text = "Claim[^1]\n\n[^1]: [DECLARED] `report.md`"
    ok, issues = core_mod.validate_citation_artifact(
        text, require_evidence=True, require_location=True,
    )
    assert ok is False
    assert any("missing page/slide/line location" in i for i in issues)
    # Evidence IS present
    assert not any("missing an evidence marker" in i for i in issues)


# ── Phase 4.6 / T47 — footnote numbering gap detection ──

def test_validate_citation_artifact_numbering_gap_opt_in():
    """T47: gap detection is opt-in. With check_sequential_numbering=True,
    a missing [^12] between [^11] and [^13] surfaces as an issue. Mirrors
    the Точка Банк prod Stage 5 calibration artifact (N=1, May 2026)."""
    text = (
        "A[^11] B[^13] C[^14]\n\n"
        "[^11]: `a.md`, page 1\n"
        "[^13]: `b.md`, page 2\n"
        "[^14]: `c.md`, page 3\n"
    )
    # Default: no gap check, only orphan/format checks run.
    ok_default, issues_default = core_mod.validate_citation_artifact(text)
    assert not any("numbering gap" in i for i in issues_default), (
        f"gap check must be opt-in; default run flagged: {issues_default}"
    )
    # Opt-in: gap is reported.
    _, issues_gap = core_mod.validate_citation_artifact(
        text, check_sequential_numbering=True
    )
    assert any("numbering gap" in i and "12" in i for i in issues_gap), (
        f"expected 'numbering gap: missing [12]' in issues, got: {issues_gap}"
    )


def test_validate_citation_artifact_numbering_no_gap():
    """T47: sequential numbering [^1][^2][^3] produces no gap issue even
    with check_sequential_numbering=True."""
    text = (
        "A[^1] B[^2] C[^3]\n\n"
        "[^1]: `a.md`, page 1\n"
        "[^2]: `b.md`, page 2\n"
        "[^3]: `c.md`, page 3\n"
    )
    _, issues = core_mod.validate_citation_artifact(
        text, check_sequential_numbering=True
    )
    assert not any("numbering gap" in i for i in issues), (
        f"unexpected gap on contiguous refs: {issues}"
    )


def test_validate_citation_artifact_numbering_multiple_gaps():
    """T47: multiple gaps in one artifact are all listed."""
    text = (
        "A[^1] B[^3] C[^5] D[^6]\n\n"
        "[^1]: `a.md`, page 1\n"
        "[^3]: `b.md`, page 2\n"
        "[^5]: `c.md`, page 3\n"
        "[^6]: `d.md`, page 4\n"
    )
    _, issues = core_mod.validate_citation_artifact(
        text, check_sequential_numbering=True
    )
    gap_issues = [i for i in issues if "numbering gap" in i]
    assert len(gap_issues) == 1, f"expected one gap line, got {gap_issues}"
    assert "2" in gap_issues[0] and "4" in gap_issues[0], (
        f"expected missing [2, 4] in gap report, got: {gap_issues[0]}"
    )


def test_validate_citation_artifact_numbering_single_ref_no_gap():
    """T47: a single footnote ref can't form a gap; expected = {N} = refs."""
    text = "Solo[^7]\n\n[^7]: `a.md`, page 1\n"
    _, issues = core_mod.validate_citation_artifact(
        text, check_sequential_numbering=True
    )
    assert not any("numbering gap" in i for i in issues)


def test_convert_pdf_pages_retries_on_failure(tmp_path, monkeypatch, silent_logger):
    """convert_pdf_pages should retry up to PDF_CONVERSION_MAX_RETRIES times."""
    pdf_path = tmp_path / "test.pdf"
    pdf_path.write_text("fake pdf", encoding="utf-8")
    md_path = tmp_path / "test.md"
    converter = tmp_path / "pdf_to_md_claude.py"
    converter.write_text("# fake converter", encoding="utf-8")

    calls = []
    sleeps = []

    class FakeResult:
        def __init__(self, rc, stdout=b"", stderr=b""):
            self.returncode = rc
            self.stdout = stdout
            self.stderr = stderr

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) < 3:
            return FakeResult(1, stderr=b"transient error")
        # On 3rd attempt, succeed and create a valid file
        md_path.write_text("# Real content " * 20, encoding="utf-8")
        return FakeResult(0)

    monkeypatch.setattr(core_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(core_mod.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(core_mod, "PDF_CONVERSION_MAX_RETRIES", 3)

    result = core_mod.convert_pdf_pages(
        pdf_path, md_path, "1-5", silent_logger, pdf_converter=converter,
    )

    assert len(calls) == 3
    assert len(sleeps) == 2
    assert result == md_path


def test_convert_pdf_pages_gives_up_after_max_retries(tmp_path, monkeypatch, silent_logger):
    """convert_pdf_pages should return None after exhausting retries."""
    pdf_path = tmp_path / "test.pdf"
    pdf_path.write_text("fake pdf", encoding="utf-8")
    md_path = tmp_path / "test.md"
    converter = tmp_path / "pdf_to_md_claude.py"
    converter.write_text("# fake", encoding="utf-8")

    class FakeResult:
        def __init__(self, rc, stderr=b""):
            self.returncode = rc
            self.stdout = b""
            self.stderr = stderr

    monkeypatch.setattr(
        core_mod.subprocess, "run",
        lambda cmd, **kw: FakeResult(1, stderr=b"error"),
    )
    monkeypatch.setattr(core_mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(core_mod, "PDF_CONVERSION_MAX_RETRIES", 2)

    result = core_mod.convert_pdf_pages(
        pdf_path, md_path, "1-5", silent_logger, pdf_converter=converter,
    )
    assert result is None
    # Broken md should be cleaned up
    assert not md_path.exists()


def test_extract_text_from_stream_json():
    """_extract_text_from_stream_json should concatenate text blocks from stream-json."""
    raw = "\n".join([
        json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "Hello "}]},
        }),
        json.dumps({"type": "result", "subtype": "success"}),
        json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "World"}]},
        }),
        "not json at all",
        "",
    ])
    result = pdf_mod._extract_text_from_stream_json(raw)
    assert result == "Hello \nWorld"


def test_extract_text_from_stream_json_empty():
    """Empty or non-JSON input should return empty string."""
    assert pdf_mod._extract_text_from_stream_json("") == ""
    assert pdf_mod._extract_text_from_stream_json("garbage\nnot json") == ""


def test_is_md_content_valid_pdf_module():
    """_is_md_content_valid from pdf_to_md_claude should match the aligned threshold."""
    # Enough real content (>= 100 chars)
    assert pdf_mod._is_md_content_valid("# Real heading\n" + "Content. " * 20) is True
    # Only HTML comments
    assert pdf_mod._is_md_content_valid("<!-- Страницы 1-5 -->") is False
    # Empty
    assert pdf_mod._is_md_content_valid("") is False
    # Below threshold (< 100 chars of real content)
    assert pdf_mod._is_md_content_valid("short") is False
    # Comments + small real content (< 100 chars)
    assert pdf_mod._is_md_content_valid("<!-- comment -->\nSome text here.") is False


def test_is_md_content_valid_pdf_module_custom_min_chars():
    """_is_md_content_valid should accept a custom min_chars parameter."""
    text = "A" * 50
    assert pdf_mod._is_md_content_valid(text, min_chars=50) is True
    assert pdf_mod._is_md_content_valid(text, min_chars=51) is False


def test_find_clean_cutoff_prefers_sentence_boundary():
    """_find_clean_cutoff should prefer sentence boundaries over hard truncation."""
    text = "First sentence. Second sentence. Third sentence. Fourth."
    # Set max_chars to land inside "Third sentence"
    max_chars = len("First sentence. Second sentence. Third")
    cutoff = core_mod._find_clean_cutoff(text, max_chars)
    # Should cut after "Second sentence. " (at the ". " boundary)
    assert cutoff <= max_chars
    assert text[:cutoff].rstrip().endswith(".")


def test_find_clean_cutoff_uses_paragraph_break():
    """_find_clean_cutoff should prefer paragraph breaks when available."""
    # The break must be past max_chars//2 for _find_clean_cutoff to accept it
    text = "A" * 30 + ".\n\n" + "B" * 40
    max_chars = 50  # break is at position 32, which is > 50//2=25
    cutoff = core_mod._find_clean_cutoff(text, max_chars)
    # Should cut right after the \n\n (2-char boundary)
    assert cutoff == 30 + len(".\n\n")
    assert text[:cutoff].endswith("\n\n")


def test_find_clean_cutoff_falls_back_to_max_chars():
    """When no boundary exists, _find_clean_cutoff should return max_chars."""
    text = "x" * 500
    cutoff = core_mod._find_clean_cutoff(text, 200)
    assert cutoff == 200


# ── T1: --from-stage forces rerun even if stage was previously completed ─────


def test_clear_completed_from_stage_drops_at_or_above_threshold(tmp_path):
    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    state_file = processing_dir / "completed_stages.json"
    state_file.write_text(
        json.dumps({"1": True, "2": True, "3": True, "4": True, "5": True, "6": True}),
        encoding="utf-8",
    )

    core_mod.clear_completed_from_stage(4, processing_dir)

    remaining = json.loads(state_file.read_text(encoding="utf-8"))
    assert remaining == {"1": True, "2": True, "3": True}


def test_clear_completed_from_stage_no_state_file_is_noop(tmp_path):
    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    core_mod.clear_completed_from_stage(3, processing_dir)
    assert not (processing_dir / "completed_stages.json").exists()


def test_main_reruns_completed_stage_when_from_stage_requests_it(
    tmp_path, monkeypatch, make_args
):
    """Regression for T1: --from-stage 5 must rerun stage 5 even if it was
    already marked completed in a prior run."""
    import orchestrator as src2

    args = make_args(tmp_path)
    args.skip_search = True
    args.from_stage = 5

    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    (processing_dir / "completed_stages.json").write_text(
        json.dumps({"1": True, "2": True, "3": True, "5": True, "6": True}),
        encoding="utf-8",
    )

    calls = []
    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "stage_5_facts_and_figures",
                        lambda *a, **kw: calls.append("stage5") or (tmp_path / "facts.md"))
    monkeypatch.setattr(src2, "stage_6_generate_strategy",
                        lambda *a, **kw: calls.append("stage6") or (tmp_path / "strategy.md"))
    monkeypatch.setattr(src2, "stage_7_confidence", lambda *a, **kw: None)

    src2.main()
    assert calls == ["stage5", "stage6"]


# ── T2: Stage 7 staleness guard + run manifest ────────────────────────────────


def test_update_run_manifest_appends_stage_records(tmp_path, make_args):
    args = make_args(tmp_path)
    processing_dir = tmp_path / "_processing"

    core_mod.update_run_manifest(3, args, processing_dir)
    core_mod.update_run_manifest(5, args, processing_dir)

    manifest = json.loads((processing_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["runs"]) == 2
    assert [r["stage"] for r in manifest["runs"]] == [3, 5]
    assert all("timestamp" in r and "model" in r and "search_engine" in r for r in manifest["runs"])


def test_stage7_warns_when_strategy_older_than_materials(
    tmp_path, monkeypatch, make_args, caplog
):
    import os

    strategy = tmp_path / "Strategy (Hypothesis) TestCo.md"
    strategy.write_text(
        "## Winning Aspiration\n\nExpand.[^1]\n\n[^1]: [DECLARED] `src.md`, page 1\n",
        encoding="utf-8",
    )
    src = tmp_path / "src.md"
    src.write_text("source", encoding="utf-8")
    (tmp_path / "sources.json").write_text(
        json.dumps({"files": [{"filename": "src.md", "source_tier": 1,
                                "document_type": "strategic_doc", "domain": "example.com",
                                "published_year": 2025}]}),
        encoding="utf-8",
    )

    # Make strategy older than the source
    old_ts = strategy.stat().st_mtime - 3600
    os.utime(strategy, (old_ts, old_ts))

    args = make_args(tmp_path)
    logger = logging.getLogger("test_stage7_stale")
    with caplog.at_level(logging.WARNING, logger="test_stage7_stale"):
        result = stage_mod.stage_7_confidence(args, logger)

    assert result is not None
    assert any("older than newest source material" in r.message for r in caplog.records)


def _make_stage7_workdir(tmp_path):
    import os

    strategy = tmp_path / "Strategy (Hypothesis) TestCo.md"
    strategy.write_text(
        "## Winning Aspiration\n\nExpand.[^1]\n\n[^1]: [DECLARED] `src.md`, page 1\n",
        encoding="utf-8",
    )
    src = tmp_path / "src.md"
    src.write_text("source", encoding="utf-8")
    (tmp_path / "sources.json").write_text(
        json.dumps({"files": [{"filename": "src.md", "source_tier": 1,
                                "document_type": "strategic_doc", "domain": "example.com",
                                "published_year": 2025}]}),
        encoding="utf-8",
    )
    # Make strategy and source share the same mtime, then bump downstream artifacts later.
    base_ts = strategy.stat().st_mtime
    os.utime(src, (base_ts, base_ts))
    return strategy, base_ts


def test_stage7_freshness_ignores_sanity_report(tmp_path, make_args, caplog):
    import os

    strategy, base_ts = _make_stage7_workdir(tmp_path)
    sanity = tmp_path / "Strategy (Hypothesis) TestCo Sanity-check Report.md"
    sanity.write_text("report", encoding="utf-8")
    os.utime(sanity, (base_ts + 3600, base_ts + 3600))

    args = make_args(tmp_path)
    logger = logging.getLogger("test_stage7_sanity_ignored")
    with caplog.at_level(logging.WARNING, logger="test_stage7_sanity_ignored"):
        result = stage_mod.stage_7_confidence(args, logger)

    assert result is not None
    assert not any(
        "older than newest source material" in r.message for r in caplog.records
    )


def test_stage7_freshness_ignores_patch_diff(tmp_path, make_args, caplog):
    import os

    strategy, base_ts = _make_stage7_workdir(tmp_path)
    patch_diff = tmp_path / "Strategy (Hypothesis) TestCo Patch Diff.md"
    patch_diff.write_text("diff", encoding="utf-8")
    os.utime(patch_diff, (base_ts + 3600, base_ts + 3600))

    args = make_args(tmp_path)
    logger = logging.getLogger("test_stage7_patchdiff_ignored")
    with caplog.at_level(logging.WARNING, logger="test_stage7_patchdiff_ignored"):
        result = stage_mod.stage_7_confidence(args, logger)

    assert result is not None
    assert not any(
        "older than newest source material" in r.message for r in caplog.records
    )


def test_stage7_freshness_still_warns_when_real_source_newer_than_downstream(
    tmp_path, make_args, caplog
):
    import os

    strategy, base_ts = _make_stage7_workdir(tmp_path)
    # Real source is newer than strategy (should warn)…
    src = tmp_path / "src.md"
    os.utime(src, (base_ts + 7200, base_ts + 7200))
    # …even when a downstream artifact is also newer (must not mask the real signal).
    sanity = tmp_path / "Strategy (Hypothesis) TestCo Sanity-check Report.md"
    sanity.write_text("report", encoding="utf-8")
    os.utime(sanity, (base_ts + 3600, base_ts + 3600))

    args = make_args(tmp_path)
    logger = logging.getLogger("test_stage7_real_source_wins")
    with caplog.at_level(logging.WARNING, logger="test_stage7_real_source_wins"):
        result = stage_mod.stage_7_confidence(args, logger)

    assert result is not None
    warnings = [r.message for r in caplog.records if "older than newest source material" in r.message]
    assert warnings, "Real source newer than strategy must still trigger freshness warning"
    assert any("src.md" in m for m in warnings), \
        f"Warning must name the real source, not a downstream artifact; got: {warnings}"


# ── T4: Pass 1 fault tolerance + extract caching ──────────────────────────────


def test_run_pass1_extract_skips_failed_chunks_and_continues(
    tmp_path, monkeypatch, make_args, silent_logger
):
    chunks = [
        [tmp_path / f"f{i}.md"] for i in range(1, 4)
    ]
    for chunk in chunks:
        for p in chunk:
            p.write_text("x", encoding="utf-8")

    call_count = {"n": 0}

    def fake_call_with_files(prompt, file_paths, *a, **kw):
        call_count["n"] += 1
        # Second chunk fails; others succeed
        idx = int(file_paths[0].name[1])  # 1, 2, or 3
        if idx == 2:
            raise RuntimeError("simulated chunk failure")
        return f"extract for {file_paths[0].name}"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)

    args = make_args(tmp_path)
    extracts, warning = stage_mod._run_pass1_extract(
        chunks, args, silent_logger,
        extract_prompt="extract", extract_task="extract",
        model="sonnet", effort="high", pass1_workers=2,
        # 1 of 3 chunks fails = 33%; default threshold is 20% → would abort.
        # Allow up to 50% so we can verify partial-success behaviour here.
        failure_threshold=0.50,
    )
    assert len(extracts) == 2  # chunks 1 and 3 succeeded, 2 was lost
    assert any("f1.md" in e for e in extracts)
    assert any("f3.md" in e for e in extracts)
    assert warning is not None
    assert "Coverage warning" in warning
    assert "1/3" in warning


def test_run_pass1_extract_caches_to_disk_and_reuses(
    tmp_path, monkeypatch, make_args, silent_logger
):
    chunks = [[tmp_path / "a.md"], [tmp_path / "b.md"]]
    for chunk in chunks:
        for p in chunk:
            p.write_text("content " * 5, encoding="utf-8")

    call_log = []

    def fake_call_with_files(prompt, file_paths, *a, **kw):
        call_log.append(file_paths[0].name)
        return f"extracted {file_paths[0].name}"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)

    args = make_args(tmp_path)
    e1, w1 = stage_mod._run_pass1_extract(
        chunks, args, silent_logger,
        extract_prompt="extract", extract_task="task1",
        model="sonnet", effort="high", pass1_workers=1,
    )
    assert len(e1) == 2
    assert w1 is None  # all chunks succeeded
    assert len(call_log) == 2

    # Second call should use the cache and not invoke call_claude_with_files
    e2, w2 = stage_mod._run_pass1_extract(
        chunks, args, silent_logger,
        extract_prompt="extract", extract_task="task1",
        model="sonnet", effort="high", pass1_workers=1,
    )
    assert e2 == e1
    assert w2 is None
    assert len(call_log) == 2  # unchanged


def test_run_pass1_extract_invalidates_cache_on_chunk_change(
    tmp_path, monkeypatch, make_args, silent_logger
):
    chunks_v1 = [[tmp_path / "a.md"]]
    (tmp_path / "a.md").write_text("v1", encoding="utf-8")

    monkeypatch.setattr(stage_mod, "call_claude_with_files",
                        lambda prompt, fp, *a, **kw: f"e:{fp[0].read_text()}")
    args = make_args(tmp_path)
    stage_mod._run_pass1_extract(
        chunks_v1, args, silent_logger,
        extract_prompt="x", extract_task="taskX",
        model="sonnet", effort="high", pass1_workers=1,
    )

    # Change content (size changes → fingerprint changes → cache invalidated)
    (tmp_path / "a.md").write_text("v2 longer", encoding="utf-8")
    out, _w = stage_mod._run_pass1_extract(
        chunks_v1, args, silent_logger,
        extract_prompt="x", extract_task="taskX",
        model="sonnet", effort="high", pass1_workers=1,
    )
    assert out == ["e:v2 longer"]


def test_run_pass1_extract_returns_empty_when_all_chunks_fail(
    tmp_path, monkeypatch, make_args, silent_logger
):
    chunks = [[tmp_path / "a.md"], [tmp_path / "b.md"]]
    for chunk in chunks:
        for p in chunk:
            p.write_text("x", encoding="utf-8")
    monkeypatch.setattr(stage_mod, "call_claude_with_files",
                        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    args = make_args(tmp_path)
    out, warning = stage_mod._run_pass1_extract(
        chunks, args, silent_logger,
        extract_prompt="x", extract_task="taskZ",
        model="sonnet", effort="high", pass1_workers=2,
    )
    assert out == []
    # When the failure rate exceeds the threshold the pass aborts cleanly
    # and the warning is suppressed (we'd rather fail than synthesize from nothing).
    assert warning is None


# ── T5: Markdown splitter for oversized files ────────────────────────────────


def test_split_markdown_text_uses_heading_boundaries():
    text = (
        "# Section A\n\n" + ("a" * 200) + "\n\n"
        "# Section B\n\n" + ("b" * 200) + "\n\n"
        "# Section C\n\n" + ("c" * 200) + "\n"
    )
    parts = core_mod._split_markdown_text(text, max_chars=300)
    # Each section is ~210-220 chars, max_chars=300 → expect 3 separate parts
    assert len(parts) >= 2
    # Heading boundaries preserved
    assert any(p.startswith("# Section A") for p in parts)
    assert any(p.startswith("# Section B") or p.startswith("# Section C") for p in parts)


def test_split_markdown_text_returns_single_when_below_limit():
    text = "# Tiny\n\nshort body\n"
    assert core_mod._split_markdown_text(text, max_chars=10_000) == [text]


def test_split_large_markdown_files_writes_split_files(tmp_path):
    big = tmp_path / "big.md"
    big.write_text(
        "# A\n\n" + ("a" * 500) + "\n\n# B\n\n" + ("b" * 500) + "\n",
        encoding="utf-8",
    )
    small = tmp_path / "small.md"
    small.write_text("# tiny\n", encoding="utf-8")
    split_dir = tmp_path / "_splits"

    out, alias_map = core_mod.split_large_markdown_files([big, small], max_chars=600, split_dir=split_dir)

    # small.md returned as-is, big.md replaced by split parts
    assert small in out
    assert big not in out
    parts = [p for p in out if p.parent == split_dir]
    assert len(parts) >= 2
    assert all(p.exists() for p in parts)
    # Alias map maps every split basename to the original basename.
    for part in parts:
        assert alias_map[part.name] == "big.md"
    # And the persisted alias file is written next to the splits.
    assert (split_dir / "_split_aliases.json").exists()
    # Each split file has a "Source: ..." header comment naming the original.
    sample = parts[0].read_text(encoding="utf-8")
    assert "Source: big.md" in sample


def test_split_large_markdown_files_keeps_small_file(tmp_path):
    p = tmp_path / "ok.md"
    p.write_text("hello", encoding="utf-8")
    split_dir = tmp_path / "_splits"
    out, alias_map = core_mod.split_large_markdown_files([p], max_chars=10_000, split_dir=split_dir)
    assert out == [p]
    assert alias_map == {}


def test_chunk_fingerprint_changes_when_file_size_changes(tmp_path):
    f = tmp_path / "x.md"
    f.write_text("a", encoding="utf-8")
    fp1 = core_mod.chunk_fingerprint([[f]])
    f.write_text("aaaa", encoding="utf-8")
    fp2 = core_mod.chunk_fingerprint([[f]])
    assert fp1 != fp2


def test_chunk_fingerprint_changes_when_content_changes_at_same_size(tmp_path):
    """Regression: fingerprint must catch byte-level changes even when size is unchanged."""
    f = tmp_path / "x.md"
    f.write_text("aaaa", encoding="utf-8")
    fp1 = core_mod.chunk_fingerprint([[f]])
    f.write_text("bbbb", encoding="utf-8")
    fp2 = core_mod.chunk_fingerprint([[f]])
    assert fp1 != fp2


def test_chunk_fingerprint_changes_when_extra_changes(tmp_path):
    """Regression: prompt/model/effort changes must invalidate the cache."""
    f = tmp_path / "x.md"
    f.write_text("stable", encoding="utf-8")
    fp1 = core_mod.chunk_fingerprint([[f]], extra="prompt_v1|model=sonnet|effort=high")
    fp2 = core_mod.chunk_fingerprint([[f]], extra="prompt_v2|model=sonnet|effort=high")
    fp3 = core_mod.chunk_fingerprint([[f]], extra="prompt_v1|model=opus|effort=high")
    assert fp1 != fp2
    assert fp1 != fp3
    assert fp2 != fp3


def test_rewrite_split_filenames_resolves_via_alias_map():
    """[SRC: foo__partNN.md, …] → [SRC: foo.md, …] via the explicit alias map."""
    alias_map = {"report__part01.md": "report.md", "report__part02.md": "report.md"}
    text = (
        "Some claim [SRC: report__part01.md, стр. 3, DIRECT]. "
        "Another claim [SRC: report__part02.md, стр. 7, INDIRECT]."
    )
    out = core_mod.rewrite_split_filenames(text, alias_map)
    assert "report__part01.md" not in out
    assert "report__part02.md" not in out
    assert "report.md, стр. 3" in out
    assert "report.md, стр. 7" in out


def test_rewrite_split_filenames_falls_back_to_stem_without_alias():
    """Even without an alias entry, the regex strips the __partNN suffix."""
    text = "Claim [SRC: foo__part03.md, стр. 1, DECLARED]."
    out = core_mod.rewrite_split_filenames(text, alias_map={})
    assert "foo__part03.md" not in out
    assert "foo.md, стр. 1" in out


def test_split_markdown_by_lines_hard_slices_long_lines():
    """Regression: a single line longer than max_chars must be hard-sliced, not passed through."""
    long_line = "x" * 5000
    parts = core_mod._split_markdown_by_lines(long_line, max_chars=1000)
    assert all(len(p) <= 1000 for p in parts)
    # Hard-sliced output must reconstitute to the original.
    assert "".join(parts) == long_line


# ── T6: Stage-specific corpus rules ──────────────────────────────────────────


def test_collect_materials_excludes_analytics_when_requested(tmp_path):
    (tmp_path / "Analytics").mkdir()
    (tmp_path / "Analytics" / "Facts and Figures.md").write_text("facts", encoding="utf-8")
    (tmp_path / "source.md").write_text("source", encoding="utf-8")

    excluded = core_mod.collect_materials(tmp_path, exclude_dirs={"Analytics"})
    names = [p.name for p in excluded]
    assert "Facts and Figures.md" not in names
    assert "source.md" in names


def test_collect_materials_includes_analytics_by_default(tmp_path):
    (tmp_path / "Analytics").mkdir()
    (tmp_path / "Analytics" / "Facts and Figures.md").write_text("facts", encoding="utf-8")
    (tmp_path / "source.md").write_text("source", encoding="utf-8")

    files = core_mod.collect_materials(tmp_path)
    names = [p.name for p in files]
    assert "Facts and Figures.md" in names
    assert "source.md" in names


# ── Prompt-template integrity ────────────────────────────────────────────────
# Regression: every real prompt template under prompts/ must format cleanly with
# its call-site keyword arguments. The previous bug was that Stage 6 had literal
# {segment} / {role} / {core business} / {Short name…} braces which made
# ``template.format(...)`` raise KeyError at runtime — but no test exercised the
# real templates, so it slipped through. Any future literal-brace placeholder in
# a prompt file will now fail this test instead of breaking the pipeline.

# (template_name, required_keys) — must match what the corresponding stages.py
# call site passes to template.format(...). Keep in sync if a stage prompt is
# refactored to take new variables.
_PROMPT_FORMAT_CONTRACTS = [
    ("research_classify_document", None),
    ("research_discover_ir", None),
    (
        "stage_1_scan_and_queries",
        {
            "company", "parent_company", "context", "summaries",
            "search_mode_instruction", "jurisdiction",
            "claude_jurisdiction_block", "ddg_jurisdiction_block",
            "language_instruction",
        },
    ),
    ("stage_2_web_research_claude", None),
    ("stage_2_web_research_ddg", None),
    ("stage_3_org_structure", None),
    ("stage_4_people_profiles", None),
    ("stage_5_facts_figures", None),
    (
        "stage_6_strategy_generation",
        {"company", "parent_company", "context", "language_instruction"},
    ),
]


# ── run_args.json persistence (reproducibility) ─────────────────────────────


def test_write_run_args_captures_context_and_all_user_facing_fields(tmp_path, make_args):
    args = make_args(tmp_path, company="Точка Банк")
    args.context = (
        "Цифровой банк для МСБ. Исключить: Точка роста, Точка кипения, точка продаж."
    )
    args.parent_company = "Финансовая группа Открытие"
    args.language = "ru"
    args.quality = "high"
    args.enable_stage_4 = True

    core_mod.write_run_args(args, args.processing_dir)
    payload = json.loads((args.processing_dir / "run_args.json").read_text(encoding="utf-8"))

    # The whole point of this artifact: --context must be captured.
    assert payload["context"] == args.context
    assert payload["company"] == "Точка Банк"
    assert payload["parent_company"] == "Финансовая группа Открытие"
    assert payload["language"] == "ru"
    assert payload["quality"] == "high"
    assert payload["enable_stage_4"] is True
    assert "timestamp_utc" in payload
    # Path objects must serialize to strings (JSON-safe).
    assert isinstance(payload["workdir"], str)


def test_write_run_args_excludes_internal_fields(tmp_path, make_args):
    """Operational/internal fields should NOT leak into the reproducibility record."""
    args = make_args(tmp_path)
    args._warn_optimal_claude = True  # internal flag set by parse_args
    args.debug = True

    core_mod.write_run_args(args, args.processing_dir)
    payload = json.loads((args.processing_dir / "run_args.json").read_text(encoding="utf-8"))

    assert "_warn_optimal_claude" not in payload
    assert "debug" not in payload
    assert "processing_dir" not in payload  # derived from workdir


def test_write_run_args_overwrites_on_each_run(tmp_path, make_args):
    """Re-running against the same workdir replaces the file with the latest invocation."""
    args = make_args(tmp_path)
    args.context = "first run"
    core_mod.write_run_args(args, args.processing_dir)

    args.context = "second run with different scope"
    core_mod.write_run_args(args, args.processing_dir)

    payload = json.loads((args.processing_dir / "run_args.json").read_text(encoding="utf-8"))
    assert payload["context"] == "second run with different scope"


# ── Truncated-citation resolver (LLM "..." abbreviation fix) ────────────────


def test_resolve_truncated_citations_substitutes_unique_prefix_match(tmp_path):
    """Real-world Точка Банк failure: Stage 5 synthesis cited
    ``01_T1_...Финансовые результаты...md`` — abbreviated. Resolver matches the
    leading ``01_T1_`` against the actual long basename and substitutes."""
    long_name = (
        "01_T1_claude_research_Финансовые результаты и ключевые показатели "
        "Точка Банк 2023-.md"
    )
    materials = [tmp_path / long_name]
    materials[0].write_text("data", encoding="utf-8")

    text = (
        "Some claim [^1].\n\n"
        f"[^1]: `01_T1_...Финансовые результаты...md`, стр. 5 — описание\n"
    )
    out, n = stage_mod._resolve_truncated_citations(text, materials)
    assert n == 1
    assert long_name in out
    assert "01_T1_..." not in out


def test_resolve_truncated_citations_handles_multiple_substitutions_in_one_doc(
    tmp_path,
):
    """A real Stage 5 dump has 10 abbreviated citations across many footnotes —
    resolver must rewrite all of them, not just the first match."""
    f1 = tmp_path / "01_T1_claude_research_Финансовые результаты Точка Банк.md"
    f2 = tmp_path / "02_T2_claude_research_Стратегия и планы развития Точка Банк.md"
    f3 = tmp_path / "03_T3_claude_research_Организационная структура Точка Банк.md"
    for path in (f1, f2, f3):
        path.write_text("data", encoding="utf-8")

    text = (
        "Claim A [^1]. Claim B [^2]. Claim C [^3].\n\n"
        "[^1]: `01_T1_...Финансовые результаты...md`, стр. 1\n"
        "[^2]: `02_T2_...Стратегия и планы...md`, стр. 2\n"
        "[^3]: `03_T3_...Организационная структура...md`, стр. 3\n"
    )
    out, n = stage_mod._resolve_truncated_citations(text, [f1, f2, f3])
    assert n == 3
    assert f1.name in out
    assert f2.name in out
    assert f3.name in out


def test_resolve_truncated_citations_leaves_ambiguous_prefix_alone(tmp_path):
    """If the leading prefix matches 2+ files, the resolver must NOT guess —
    let the validator + LLM-repair handle it."""
    f1 = tmp_path / "01_T1_first.md"
    f2 = tmp_path / "01_T1_second.md"
    for path in (f1, f2):
        path.write_text("data", encoding="utf-8")

    text = "Claim [^1].\n\n[^1]: `01_T1_...something...md`, стр. 5\n"
    out, n = stage_mod._resolve_truncated_citations(text, [f1, f2])
    assert n == 0
    assert "01_T1_..." in out  # untouched


def test_resolve_truncated_citations_leaves_no_match_alone(tmp_path):
    """If no material matches the prefix, leave the citation as-is so the
    validator surfaces it as a real broken reference."""
    materials = [tmp_path / "real_file.md"]
    materials[0].write_text("data", encoding="utf-8")

    text = "Claim [^1].\n\n[^1]: `99_TX_...nonexistent...md`, стр. 5\n"
    out, n = stage_mod._resolve_truncated_citations(text, materials)
    assert n == 0
    assert "99_TX_..." in out


def test_resolve_truncated_citations_ignores_non_truncated_filenames(tmp_path):
    """Already-correct filenames must be pass-through (no spurious rewrites)."""
    f = tmp_path / "01_T1_Точка_full.md"
    f.write_text("data", encoding="utf-8")

    text = "Claim [^1].\n\n[^1]: `01_T1_Точка_full.md`, стр. 5\n"
    out, n = stage_mod._resolve_truncated_citations(text, [f])
    assert n == 0
    assert out == text


def test_resolve_truncated_citations_skips_too_short_prefix(tmp_path):
    """A short prefix (<5 chars) is too generic to be uniquely identifying.
    Refuse to guess — better to fail validation than silently substitute the
    wrong file. The threshold has to clear bare numeric/separator prefixes
    like "01_" (3 chars) and "01_T" (4 chars) which could match many files
    in a future corpus reorganisation."""
    f1 = tmp_path / "01_T1_real.md"
    f2 = tmp_path / "01_T_other.md"
    for path in (f1, f2):
        path.write_text("data", encoding="utf-8")

    # 2-char prefix — definitely too generic.
    out, n = stage_mod._resolve_truncated_citations(
        "Claim [^1].\n\n[^1]: `01...real.md`, стр. 5\n", [f1, f2],
    )
    assert n == 0
    assert "01..." in out

    # 3-char prefix "01_" — also rejected by the new threshold (≥5).
    out, n = stage_mod._resolve_truncated_citations(
        "Claim [^1].\n\n[^1]: `01_...real.md`, стр. 5\n", [f1],
    )
    assert n == 0
    assert "01_..." in out

    # 4-char prefix "01_T" — still rejected (could match 01_T1_, 01_T2_, etc).
    out, n = stage_mod._resolve_truncated_citations(
        "Claim [^1].\n\n[^1]: `01_T...real.md`, стр. 5\n", [f1, f2],
    )
    assert n == 0
    assert "01_T..." in out

    # 5-char prefix "01_T1" — accepted (unique identifier under Stage 2 naming).
    out, n = stage_mod._resolve_truncated_citations(
        "Claim [^1].\n\n[^1]: `01_T1...real.md`, стр. 5\n", [f1],
    )
    assert n == 1
    assert "01_T1_real.md" in out


def test_resolve_truncated_citations_returns_zero_on_empty_inputs():
    """No materials, or no '...' anywhere → fast-path returns input unchanged."""
    text = "Plain markdown, `valid.md` reference, no abbreviations."
    out, n = stage_mod._resolve_truncated_citations(text, [])
    assert n == 0
    assert out == text


# ── Failed-draft persistence on citation validation failure ────────────────


def test_repair_citation_artifact_resolver_runs_on_repaired_draft_too(
    tmp_path, monkeypatch, make_args, silent_logger,
):
    """Regression: when the LLM repair attempt itself returns abbreviated
    filenames (despite the prompt rule), the deterministic resolver must run
    again on the repaired draft before re-validation. Otherwise we'd waste a
    call and still fail Stage 5."""
    import stages as stage_mod

    args = make_args(tmp_path)
    long_name = "01_T1_claude_research_Финансовые результаты Точка Банк.md"
    materials = [tmp_path / long_name]
    materials[0].write_text("data", encoding="utf-8")

    # Initial draft has a NON-abbreviated but unknown filename → resolver
    # can't help on the initial pass, repair attempt is triggered.
    initial_draft = (
        "Claim [^1].\n\n## Sources\n[^1]: `wrong.md`, стр. 5 — описание\n"
    )

    # Repair Claude returns an abbreviated filename — the resolver MUST
    # rewrite it before the second validation runs.
    def fake_repair(prompt, files, *a, **kw):
        return (
            "Claim [^1].\n\n## Sources\n"
            "[^1]: `01_T1_...Финансовые результаты...md`, стр. 5 — описание\n"
        )

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_repair)
    monkeypatch.setattr(stage_mod, "_postprocess_citations", lambda text, *a, **kw: text)

    # Use the real validator so we exercise the full path — only "wrong.md"
    # and "01_T1_...Финансовые...md" are unknown; substituting in the resolver
    # makes the repaired draft validate.
    result, ok, issues = stage_mod._repair_citation_artifact(
        initial_draft, args=args, logger=silent_logger, materials=materials,
    )

    # The resolver-on-repaired-draft is the only way this passes — without it,
    # the repaired draft would still cite the abbreviated form and fail validation.
    assert ok is True, f"Expected success, got issues: {issues}"
    assert long_name in result
    assert "01_T1_..." not in result


def test_repair_citation_artifact_dumps_initial_draft_on_unrepairable_failure(
    tmp_path, make_args, silent_logger,
):
    """When validation fails AND the issues are not repairable, the initial draft
    should be saved to ``_processing/<label>_initial_draft.md`` so a human can
    see what synthesis produced and what was wrong."""
    args = make_args(tmp_path)
    materials = [tmp_path / "src.md"]
    materials[0].write_text("source content", encoding="utf-8")

    # An artifact with NO footnotes at all is now treated as repairable, so use a
    # genuinely unrepairable case instead: orphan reference with no Sources section
    # but at least one well-formed footnote so the path takes the "validate fails,
    # not repairable, dump initial, return early" branch.
    draft = """# Note
Body text without any factual citations.
"""

    # Mock the validator to return a non-repairable issue list deterministically.
    import stages as stage_mod
    orig_validate = stage_mod.validate_citation_artifact

    def fake_validate(text, **kwargs):
        return False, ["draft is too short"]  # not in the repairable patterns

    stage_mod.validate_citation_artifact = fake_validate
    try:
        result, ok, issues = stage_mod._repair_citation_artifact(
            draft, args=args, logger=silent_logger, materials=materials,
            failure_dump_label="stage_5_facts",
        )
    finally:
        stage_mod.validate_citation_artifact = orig_validate

    assert ok is False
    dump = args.processing_dir / "stage_5_facts_initial_draft.md"
    assert dump.exists()
    content = dump.read_text(encoding="utf-8")
    assert "Citation validation failed" in content
    assert "draft is too short" in content
    assert "# Note" in content  # original body preserved
    # No repair attempt → no repaired_draft file.
    assert not (args.processing_dir / "stage_5_facts_repaired_draft.md").exists()


def test_repair_citation_artifact_dumps_both_drafts_when_repair_attempted_but_fails(
    tmp_path, monkeypatch, make_args, silent_logger,
):
    """When initial validation fails AND repair was attempted AND repair output
    still doesn't validate, both drafts should be persisted so a human can
    diff them and understand what the repair did (or didn't) change."""
    import stages as stage_mod

    args = make_args(tmp_path)
    materials = [tmp_path / "src.md"]
    materials[0].write_text("source", encoding="utf-8")

    initial_draft = "# Note\n\nClaim without citation [^1]\n\n## Sources\n[^1]: missing-file.md\n"

    # First validate call (on initial draft) fails with a repairable pattern;
    # second call (on repaired output) also fails — exactly the Stage 5 failure
    # mode we just hit on Точка Банк.
    call_count = {"n": 0}

    def fake_validate(text, **kwargs):
        call_count["n"] += 1
        return False, ["unknown markdown filename: missing-file.md"]

    def fake_call_with_files(prompt, files, *a, **kw):
        return "# Note\n\nClaim [^1]\n\n## Sources\n[^1]: still-broken.md\n"

    monkeypatch.setattr(stage_mod, "validate_citation_artifact", fake_validate)
    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)
    monkeypatch.setattr(
        stage_mod, "_postprocess_citations", lambda text, *a, **kw: text,
    )

    result, ok, issues = stage_mod._repair_citation_artifact(
        initial_draft, args=args, logger=silent_logger, materials=materials,
        failure_dump_label="stage_5_facts",
    )

    assert ok is False
    assert call_count["n"] == 2  # initial + repaired both validated

    initial_path = args.processing_dir / "stage_5_facts_initial_draft.md"
    repaired_path = args.processing_dir / "stage_5_facts_repaired_draft.md"
    assert initial_path.exists()
    assert repaired_path.exists()

    initial_content = initial_path.read_text(encoding="utf-8")
    repaired_content = repaired_path.read_text(encoding="utf-8")
    # Initial dump preserves the original draft body.
    assert "missing-file.md" in initial_content
    # Repaired dump preserves what the repair attempt actually returned.
    assert "still-broken.md" in repaired_content
    # Both have the diagnostic header listing issues.
    assert "Citation validation failed" in initial_content
    assert "Citation validation failed" in repaired_content


def test_repair_citation_artifact_no_dump_on_success(
    tmp_path, monkeypatch, make_args, silent_logger,
):
    """Happy path: when validation passes on the initial draft, no diagnostic
    files should be written — the dump is purely a failure-mode artifact."""
    import stages as stage_mod
    args = make_args(tmp_path)
    materials = [tmp_path / "src.md"]
    materials[0].write_text("ok", encoding="utf-8")

    monkeypatch.setattr(stage_mod, "validate_citation_artifact", lambda text, **kw: (True, []))

    result, ok, issues = stage_mod._repair_citation_artifact(
        "valid draft", args=args, logger=silent_logger, materials=materials,
        failure_dump_label="stage_5_facts",
    )
    assert ok is True
    assert not (args.processing_dir / "stage_5_facts_initial_draft.md").exists()
    assert not (args.processing_dir / "stage_5_facts_repaired_draft.md").exists()


@pytest.mark.parametrize("template_name,required_keys", _PROMPT_FORMAT_CONTRACTS)
def test_prompt_template_formats_without_keyerror(template_name, required_keys):
    """Every real prompt under prompts/ must str.format() without raising.

    For templates with declared call-site contracts (Stage 1 and Stage 6), we also
    assert that *only* the declared placeholders exist — any literal `{foo}` that
    isn't in the contract is treated as the same bug class as the original issue.
    """
    import re
    template_path = Path(__file__).parent.parent / "prompts" / f"{template_name}.md"
    text = template_path.read_text(encoding="utf-8")
    placeholders = {m.group(1) for m in re.finditer(r"\{([^{}]*)\}", text)}

    if required_keys is not None:
        unknown = placeholders - required_keys
        assert not unknown, (
            f"{template_name}.md contains unknown placeholders {unknown}; "
            f"either add them to the call site or escape as {{{{name}}}}."
        )

    # Even for templates we don't pin a contract on, format with empty strings
    # for every placeholder we found — this catches stray literal braces from
    # examples like '{segment}' or '{Short name of the dilemma}'.
    test_vars = {p: "" for p in placeholders}
    try:
        text.format(**test_vars)
    except (KeyError, IndexError, ValueError) as e:
        pytest.fail(
            f"{template_name}.md failed to format: {type(e).__name__}: {e}. "
            f"Likely a literal `{{...}}` example needs escaping as `{{{{...}}}}` "
            f"or replacing with `<...>`."
        )
