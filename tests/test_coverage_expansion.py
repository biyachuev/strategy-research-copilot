import json
import logging
from pathlib import Path

import pytest

from conftest import core_mod, pdf_mod, stage_mod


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
