import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import core_mod, src2, stage_mod


def test_collect_materials_excludes_metadata_and_prompts(tmp_path):
    (tmp_path / "notes.md").write_text("useful")
    (tmp_path / "README.md").write_text("metadata")
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "stage_1_scan_and_queries.md").write_text("prompt")

    files = src2.collect_materials(tmp_path)

    assert [p.name for p in files] == ["notes.md"]


def test_collect_materials_excludes_pdf_sidecar_dir(tmp_path):
    """Files inside Materials/IR Research/**/pdf/ should be excluded from the analytical corpus."""
    (tmp_path / "notes.md").write_text("useful")
    pdf_dir = tmp_path / "Materials" / "IR Research" / "Acme" / "pdf"
    pdf_dir.mkdir(parents=True)
    (pdf_dir / "report.md").write_text("sidecar — should be excluded")
    md_dir = tmp_path / "Materials" / "IR Research" / "Acme" / "md"
    md_dir.mkdir(parents=True)
    (md_dir / "report.md").write_text("canonical — should be included")

    files = src2.collect_materials(tmp_path)

    names = [p.name for p in files]
    assert "notes.md" in names
    # Only the canonical md/ version should be collected, not the pdf/ sidecar.
    assert names.count("report.md") == 1
    assert any("md" in str(p.parent) and "pdf" not in str(p.parent) for p in files if p.name == "report.md")


def test_collect_materials_keeps_arbitrary_pdf_dir(tmp_path):
    """A user-created pdf/ folder outside IR Research should NOT be excluded."""
    (tmp_path / "notes.md").write_text("useful")
    arbitrary_pdf_dir = tmp_path / "some" / "other" / "pdf"
    arbitrary_pdf_dir.mkdir(parents=True)
    (arbitrary_pdf_dir / "report.md").write_text("user data in pdf/ folder")

    files = src2.collect_materials(tmp_path)

    names = [p.name for p in files]
    assert "notes.md" in names
    assert "report.md" in names


def test_find_convertible_files_finds_pdf_and_docx_without_md(tmp_path):
    (tmp_path / "deck.pdf").write_text("pdf placeholder")
    (tmp_path / "brief.docx").write_text("docx placeholder")
    (tmp_path / "ready.pdf").write_text("pdf placeholder")
    (tmp_path / "ready.md").write_text("already converted")

    files = src2.find_convertible_files(tmp_path)

    assert [p.name for p in files] == ["brief.docx", "deck.pdf"]


def test_find_convertible_files_skips_ir_pdf_with_parallel_md_cache(tmp_path):
    pdf = tmp_path / "Materials" / "IR Research" / "Acme" / "pdf" / "report.pdf"
    md = tmp_path / "Materials" / "IR Research" / "Acme" / "md" / "report.md"
    pdf.parent.mkdir(parents=True)
    md.parent.mkdir(parents=True)
    pdf.write_text("pdf placeholder")
    md.write_text("already converted")

    files = src2.find_convertible_files(tmp_path)

    assert files == []


def test_find_convertible_files_skips_research_dir_pdfs(tmp_path):
    """PDFs inside research_dir (IR Research) should be excluded when exclude_dirs is set."""
    ir_dir = tmp_path / "Materials" / "IR Research"
    ir_pdf = ir_dir / "Acme" / "pdf" / "annual.pdf"
    ir_pdf.parent.mkdir(parents=True)
    ir_pdf.write_text("pdf placeholder")
    # A top-level PDF should still be found.
    (tmp_path / "deck.pdf").write_text("pdf placeholder")

    files = src2.find_convertible_files(tmp_path, exclude_dirs=[ir_dir])

    assert [p.name for p in files] == ["deck.pdf"]


def test_qp_respects_model_override(tmp_path, make_args):
    args = make_args(tmp_path, model="haiku")
    effort, model = core_mod._qp(args, "synthesize")

    assert effort == "medium"
    assert model == "haiku"


def test_detect_jurisdiction_picks_russian_for_cyrillic_in_name():
    """Cyrillic in company or parent name is a strong, intent-revealing signal."""
    assert core_mod._detect_jurisdiction("Тинькофф", None, None) == "russian"
    assert core_mod._detect_jurisdiction("MTS Bank", "АФК Система", None) == "russian"


def test_detect_jurisdiction_picks_russian_for_explicit_ru_hint_in_context():
    """Explicit RU hints in context (Россия / СНГ / MOEX / ЦБР / .ru) trigger Russian."""
    assert core_mod._detect_jurisdiction("Some LLC", None, "primary market: Россия и СНГ") == "russian"
    assert core_mod._detect_jurisdiction("ACME", None, "moex-listed issuer") == "russian"
    assert core_mod._detect_jurisdiction("Acme", None, "domain: example.ru") == "russian"


def test_detect_jurisdiction_ignores_cyrillic_only_context():
    """Russian-speaking users write notes in Russian about non-Russian companies — that
    should NOT trigger the Russian source list. Regression for a real-world false-positive
    on e.g. Apple with --context "фокус на облачных сервисах"."""
    assert core_mod._detect_jurisdiction("Apple", None, "фокус на облачных сервисах") == "international"
    assert core_mod._detect_jurisdiction("OpenAI", "Microsoft", "интересует подход к safety") == "international"


def test_detect_jurisdiction_defaults_to_international():
    assert core_mod._detect_jurisdiction("Acme Corp", None, None) == "international"
    assert core_mod._detect_jurisdiction("OpenAI", "Microsoft", "US AI lab") == "international"


def test_build_jurisdiction_blocks_substitutes_company_and_picks_correct_block():
    claude_ru, ddg_ru = core_mod._build_jurisdiction_blocks("russian", "X5")
    # Russian-specific markers should appear; international ones should not.
    assert "e-disclosure.ru" in claude_ru
    assert "smart-lab.ru" in ddg_ru
    assert "SEC" not in claude_ru
    assert "linkedin.com/jobs" not in ddg_ru
    # {company} placeholder must be substituted (not leak through).
    assert '"X5"' in ddg_ru
    assert "{company}" not in ddg_ru

    claude_int, ddg_int = core_mod._build_jurisdiction_blocks("international", "Acme")
    assert "SEC" in claude_int
    assert "linkedin.com/jobs" in ddg_int
    # No Russian-specific sources leak into the international block.
    assert "e-disclosure.ru" not in claude_int
    assert "smart-lab.ru" not in ddg_int


def test_validate_stage1_output_by_mode():
    # Claude mode: 11-20 themes. Mandatory enumerated items in the prompt now
    # number 13 (5 narrative + 7 primary + 1 disconfirming); validator allows
    # ±slack around the prompt's 13-16 target.
    assert src2.validate_stage_1_output("claude", [f"theme {i}" for i in range(14)])
    assert src2.validate_stage_1_output("claude", [f"theme {i}" for i in range(11)])
    assert not src2.validate_stage_1_output("claude", [f"theme {i}" for i in range(10)])
    assert not src2.validate_stage_1_output("claude", [f"theme {i}" for i in range(21)])
    # DDG mode: 18-45 queries. Floor matches INT-jurisdiction minimum (~23 with
    # one missing bucket); ceiling matches RU multi-segment with optional adds.
    assert src2.validate_stage_1_output("ddg", [f"query {i}" for i in range(25)])
    assert src2.validate_stage_1_output("ddg", [f"query {i}" for i in range(18)])
    assert not src2.validate_stage_1_output("ddg", [f"query {i}" for i in range(15)])
    assert not src2.validate_stage_1_output("ddg", [f"query {i}" for i in range(50)])


def test_validate_stage4_selection_and_profile():
    people = [{"name": f"Person {i}", "position": "VP"} for i in range(5)]
    assert src2.validate_stage_4_selection(people)
    # 2 people is now the minimum (companies like OZON have very few public executives)
    assert src2.validate_stage_4_selection([{"name": "A", "position": "CEO"}, {"name": "B", "position": "CFO"}])
    assert not src2.validate_stage_4_selection([{"name": "Only One", "position": "CEO"}])
    assert not src2.validate_stage_4_selection([{"name": "Only Name"}])
    assert src2.validate_stage_4_profile(
        "\n".join(
            [
                "### General Information",
                "### Education",
                "### Career Path",
                "### Key Areas of Responsibility",
                "### Strategic Goals and Vision",
                "### Signals from Public Statements (what they value)",
                "### Questions You Can Ask",
                "### Public Materials",
            ]
        )
    )
    assert not src2.validate_stage_4_profile("# Wrong heading")
    assert not src2.validate_stage_4_profile("### General Information\n\n### Career Path")


def test_validate_citation_artifact_rejects_unknown_filenames():
    text = "Fact[^1]\n\n[^1]: [SUPPORTED] `ghost.md`, page 1"

    is_valid, issues = core_mod.validate_citation_artifact(
        text,
        allowed_filenames={"real.md"},
    )

    assert is_valid is False
    assert any("unknown markdown filename" in issue for issue in issues)


def test_validate_citation_artifact_accepts_relative_material_path():
    text = "Fact[^1]\n\n[^1]: [SUPPORTED] `Materials/Articles/report.md`, строки 10-12"

    is_valid, issues = core_mod.validate_citation_artifact(
        text,
        allowed_filenames={"report.md"},
    )

    assert is_valid is True
    assert issues == []


def test_sanitize_filename_uses_safe_fallback_and_avoids_reserved_names():
    assert core_mod.sanitize_filename("../") == "untitled"
    assert core_mod.sanitize_filename("   ") == "untitled"
    assert core_mod.sanitize_filename("CON") == "_CON"
    assert core_mod.sanitize_filename("CON.txt") == "_CON.txt"


def test_truncate_text_for_prompt_prefers_boundary():
    text = ("A" * 29_500) + ". " + ("B" * 1_000)

    truncated = core_mod.truncate_text_for_prompt(text, max_chars=30_000)

    assert truncated.endswith("[...text truncated...]")
    assert len(truncated) < len(text)
    # The truncation should break at the ". " boundary
    note = "\n\n[...text truncated...]"
    body = truncated[: -len(note)]
    assert body.endswith(".")


def test_split_stage4_template_requires_marker():
    assert stage_mod._split_stage_4_template("no marker here") is None
    parts = stage_mod._split_stage_4_template("Stage 4a\n# Stage 4b:\nStage 4b")
    assert parts == ("Stage 4a\n", "# Stage 4b:\nStage 4b")


def test_stage1_injects_selected_search_mode_instruction(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    (tmp_path / "company.md").write_text("test")

    captured = {}

    def fake_call(prompt, *args, **kwargs):
        captured["prompt"] = prompt
        return json.dumps([f"theme {i}" for i in range(1, 14)])

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)

    args = make_args(tmp_path, search_engine="claude")
    queries = src2.stage_1_scan_and_queries(args, silent_logger, prompts_dir)

    assert queries is not None
    assert "Claude WebSearch mode" in captured["prompt"]
    assert "Do not return DDG-style keyword queries." in captured["prompt"]


def test_stage1_includes_file_content_previews(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    (tmp_path / "company.md").write_text("Revenue grew 20% year over year.\nKey priority: enterprise expansion.")

    captured = {}

    def fake_call(prompt, *args, **kwargs):
        captured["prompt"] = prompt
        return json.dumps([f"theme {i}" for i in range(1, 14)])

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)

    args = make_args(tmp_path, search_engine="claude")
    queries = src2.stage_1_scan_and_queries(args, silent_logger, prompts_dir)

    assert queries is not None
    assert "company.md: Revenue grew 20% year over year." in captured["prompt"]
    assert "Key priority: enterprise expansion." in captured["prompt"]


# Phase 4: Stage 3 now goes through 3a (JSON) → M1 → 3b (markdown).
# Tests that drive stage_3_org_structure end-to-end need their LLM mock
# to return valid JSON on the 3a synthesize call and markdown on the
# 3b render call. Helper below produces a schema-clean empty payload.
_PHASE4_VALID_PAYLOAD = {
    "entities": [],
    "shareholders": [],
    "executives": [],
    "circles": [],
    "appointments": [],
    "external_speakers": [],
    "metadata": {"as_of_date": None, "data_completeness": "full", "notes": ""},
}


def _phase4_call_claude(prompt: str, *args, **kwargs) -> str:
    """Dual-path mock: returns 3a JSON for the extraction synthesis call,
    markdown for the 3b render call. The 3b prompt is recognisable by its
    "Validated 3a JSON Payload" section header.
    """

    if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
        return "# Org Structure\n\nMocked Stage 3b output."
    return "```json\n" + json.dumps(_PHASE4_VALID_PAYLOAD) + "\n```"


def test_stage3_two_pass_uses_file_aware_calls(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    chunk_file = tmp_path / "chunk.md"
    chunk_file.write_text("x" * 120_000)

    monkeypatch.setattr(stage_mod, "collect_materials", lambda workdir, **kw: [chunk_file])
    monkeypatch.setattr(stage_mod, "estimate_text_size", lambda files: stage_mod.MAX_CONTEXT_CHARS + 1)

    calls = []

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        calls.append((prompt, list(file_paths)))
        return "extract"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)
    monkeypatch.setattr(stage_mod, "call_claude", _phase4_call_claude)

    args = make_args(tmp_path)
    output = src2.stage_3_org_structure(args, silent_logger, prompts_dir)

    assert output is not None
    # Phase 4: return is (Path, M1ValidationOutcome) tuple.
    assert isinstance(output, tuple) and len(output) == 2
    assert len(calls) == 1
    assert calls[0][1] == [chunk_file]
    assert "Extract ALL mentions" in calls[0][0]


def test_stage3_two_pass_reduces_extracts_when_combined_too_large(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    chunk_a = tmp_path / "a.md"
    chunk_b = tmp_path / "b.md"
    chunk_a.write_text("a", encoding="utf-8")
    chunk_b.write_text("b", encoding="utf-8")

    monkeypatch.setattr(stage_mod, "collect_materials", lambda workdir, **kw: [chunk_a, chunk_b])
    monkeypatch.setattr(stage_mod, "estimate_text_size", lambda files: stage_mod.MAX_CONTEXT_CHARS + 1)
    monkeypatch.setattr(stage_mod, "chunk_file_list", lambda files, max_chars: [[chunk_a], [chunk_b]])

    extract_calls = []
    synthesis_prompts = []

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        extract_calls.append((prompt, list(file_paths)))
        return "X" * 90

    def fake_call(prompt, *args, **kwargs):
        synthesis_prompts.append(prompt)
        if "Consolidate extracted organizational evidence" in prompt:
            return "condensed"
        # Phase 4: 3a synthesize expects JSON, 3b render expects markdown.
        if "Validated 3a JSON Payload" in prompt or "Render the final Stage 3" in prompt:
            return "# Org Structure\n\nMocked 3b output."
        return "```json\n" + json.dumps(_PHASE4_VALID_PAYLOAD) + "\n```"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)
    monkeypatch.setattr(stage_mod, "call_claude", fake_call)

    args = make_args(tmp_path)
    args.max_context_chars = 100

    output = src2.stage_3_org_structure(args, silent_logger, prompts_dir)

    assert output is not None
    assert len(extract_calls) == 2
    assert any("Consolidate extracted organizational evidence" in prompt for prompt in synthesis_prompts)


def test_stage2_claude_saves_originals(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    calls = []

    def fake_call(prompt, *args, **kwargs):
        return "# Theme\n\nSource: https://example.com/page\n\n" + ("x" * 250)

    def fake_save_originals(article_text, originals_dir, article_index, logger):
        calls.append((article_text, originals_dir, article_index))

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)
    monkeypatch.setattr(stage_mod, "save_original_pages", fake_save_originals)

    args = make_args(tmp_path)
    result = src2.stage_2_claude_web_search(["theme one"], args, silent_logger, prompts_dir)

    assert result is not None
    assert len(calls) == 1
    assert calls[0][1].name.endswith("Originals")
    assert calls[0][2] == 1


def test_stage2_claude_avoids_filename_collisions(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    monkeypatch.setattr(
        stage_mod,
        "call_claude",
        lambda *a, **kw: "# Theme\n\nSource: https://example.com/page\n\n" + ("x" * 250),
    )
    monkeypatch.setattr(stage_mod, "save_original_pages", lambda *a, **kw: None)

    args = make_args(tmp_path)
    args.research_workers = 1

    result = src2.stage_2_claude_web_search(["A/B", "AB"], args, silent_logger, prompts_dir)

    assert result is not None
    assert len(result) == 2
    assert len({p.name for p in result}) == 2
    assert len(list((tmp_path / "Materials" / "Articles").glob("*.md"))) == 2


def test_stage2_ddg_avoids_filename_collisions(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    class FakeDDGS:
        def __init__(self, timeout=30):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def text(self, query, max_results=5):
            return [
                {"href": "https://example.com/a", "title": "Same title", "body": "summary a"},
                {"href": "https://example.com/b", "title": "Same title", "body": "summary b"},
            ]

    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "trafilatura", object())
    monkeypatch.setattr(stage_mod, "requests", object())
    monkeypatch.setattr(stage_mod, "fetch_url_text", lambda *a, **kw: "x" * 500)
    monkeypatch.setattr(
        stage_mod,
        "call_claude",
        lambda *a, **kw: json.dumps(
            {
                "relevant": True,
                "title": "Same/Title",
                "content": "Useful article content",
                "source_tier": 3,
                "date": "2024-01",
            }
        ),
    )

    args = make_args(tmp_path, search_engine="ddg")
    args.download_workers = 1
    args.max_articles = 2

    result = src2.stage_2_ddg_search(["query"], args, silent_logger, prompts_dir)

    assert result is not None
    assert len(result) == 2
    assert len({p.name for p in result}) == 2
    assert len(list((tmp_path / "Materials" / "Articles").glob("*.md"))) == 2


def test_fetch_url_text_skips_large_responses(monkeypatch):
    class FakeResponse:
        headers = {"Content-Length": "999999", "Content-Type": "text/html"}
        encoding = "utf-8"

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=16384, decode_unicode=False):
            yield b"ignored"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(core_mod, "requests", type("Req", (), {"get": staticmethod(lambda *a, **kw: FakeResponse())}))
    monkeypatch.setattr(core_mod, "trafilatura", object())
    monkeypatch.setattr(core_mod, "_is_private_url", lambda url: False)

    assert core_mod.fetch_url_text("https://example.com", max_bytes=1024) is None


def test_fetch_url_text_rejects_non_http_schemes(monkeypatch):
    called = {"value": False}

    def fake_get(*args, **kwargs):
        called["value"] = True
        raise AssertionError("requests.get should not be called for unsupported schemes")

    monkeypatch.setattr(core_mod, "requests", type("Req", (), {"get": staticmethod(fake_get)}))
    monkeypatch.setattr(core_mod, "trafilatura", object())

    assert core_mod.fetch_url_text("file:///etc/passwd") is None
    assert core_mod.fetch_url_text("ftp://example.com/file.txt") is None
    assert called["value"] is False


def test_is_private_url_blocks_private_addresses():
    assert core_mod._is_private_url("http://127.0.0.1/admin") is True
    assert core_mod._is_private_url("http://10.0.0.1/secret") is True
    assert core_mod._is_private_url("http://192.168.1.1/") is True
    assert core_mod._is_private_url("http://[::1]/") is True
    assert core_mod._is_private_url("http://169.254.169.254/latest/meta-data/") is True


def test_is_private_url_allows_public_addresses():
    assert core_mod._is_private_url("https://1.1.1.1/") is False
    assert core_mod._is_private_url("https://8.8.8.8/dns") is False


def test_is_private_url_blocks_empty_hostname():
    assert core_mod._is_private_url("http:///path") is True


def test_fetch_url_text_rejects_private_urls(monkeypatch):
    called = {"value": False}

    def fake_get(*args, **kwargs):
        called["value"] = True
        raise AssertionError("requests.get should not be called for private URLs")

    monkeypatch.setattr(core_mod, "requests", type("Req", (), {"get": staticmethod(fake_get)}))
    monkeypatch.setattr(core_mod, "trafilatura", object())

    assert core_mod.fetch_url_text("http://127.0.0.1/admin") is None
    assert core_mod.fetch_url_text("http://192.168.1.1/") is None
    assert called["value"] is False



def test_two_pass_or_direct_small_corpus(tmp_path, monkeypatch, make_args, silent_logger):
    """When total_size <= max_context_chars, should use single-pass with call_claude_with_files."""
    md_file = tmp_path / "small.md"
    md_file.write_text("small content", encoding="utf-8")

    calls = []

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        calls.append("with_files")
        return "# Result"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: pytest.fail("should not be called"))

    args = make_args(tmp_path)
    result = stage_mod._two_pass_or_direct(
        [md_file], args, silent_logger,
        prompt="Test prompt",
        extract_prompt="Extract test",
        extract_task="extract",
        synthesize_task="synthesize",
        reduction_instruction="Reduce",
        reduction_task="extract",
    )

    assert result == "# Result"
    assert calls == ["with_files"]


def test_two_pass_or_direct_returns_none_for_empty_materials(tmp_path, monkeypatch, make_args, silent_logger):
    monkeypatch.setattr(stage_mod, "call_claude_with_files", lambda *a, **kw: pytest.fail("should not be called"))

    args = make_args(tmp_path)
    result = stage_mod._two_pass_or_direct(
        [], args, silent_logger,
        prompt="Test prompt",
        extract_prompt="Extract test",
        extract_task="extract",
        synthesize_task="synthesize",
        reduction_instruction="Reduce",
        reduction_task="extract",
    )

    assert result is None


def test_two_pass_or_direct_large_corpus(tmp_path, monkeypatch, make_args, silent_logger):
    """When total_size > max_context_chars, should use two-pass with extract then synthesize."""
    chunk = tmp_path / "big.md"
    chunk.write_text("x" * 200, encoding="utf-8")

    monkeypatch.setattr(stage_mod, "estimate_text_size", lambda files: 200_000)

    extract_calls = []
    claude_calls = []

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        extract_calls.append(prompt)
        return "extracted data"

    def fake_call(prompt, *args, **kwargs):
        claude_calls.append(prompt)
        return "# Synthesized"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)
    monkeypatch.setattr(stage_mod, "call_claude", fake_call)

    args = make_args(tmp_path)
    args.max_context_chars = 100
    result = stage_mod._two_pass_or_direct(
        [chunk], args, silent_logger,
        prompt="Synthesize prompt",
        extract_prompt="Extract all data",
        extract_task="extract",
        synthesize_task="synthesize",
        reduction_instruction="Consolidate",
        reduction_task="extract",
    )

    assert result == "# Synthesized"
    assert len(extract_calls) >= 1
    assert "Extract all data" in extract_calls[0]
    assert any("Synthesize prompt" in p for p in claude_calls)


def test_stage4_fails_cleanly_when_prompt_marker_missing(tmp_path, monkeypatch, make_args, silent_logger):
    org_file = tmp_path / "Org Structure (Hypothesis) TestCo.md"
    org_file.write_text("# Org Structure", encoding="utf-8")

    monkeypatch.setattr(stage_mod, "load_prompt", lambda *a, **kw: "broken template")

    args = make_args(tmp_path)
    args.enable_stage_4 = True
    result = src2.stage_4_people_profiles(args, silent_logger, tmp_path)

    assert result is None


def test_main_exits_on_stage_failure(tmp_path, monkeypatch, make_args):
    args = make_args(tmp_path)
    args.skip_search = True
    args.enable_stage_4 = False

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: None)
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", lambda *a, **kw: pytest.fail("should not reach stage 5"))

    with pytest.raises(SystemExit) as exc:
        src2.main()

    assert exc.value.code == 1


def test_get_completed_stages_tolerates_corrupt_json(tmp_path):
    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    (processing_dir / "completed_stages.json").write_text("{broken", encoding="utf-8")

    assert core_mod.get_completed_stages(processing_dir) == set()


def test_main_runs_stage0_before_stage1(tmp_path, monkeypatch, make_args):
    args = make_args(tmp_path)
    args.skip_search = True

    calls = []

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: calls.append("stage0") or [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: tmp_path / "org.md")
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", lambda *a, **kw: tmp_path / "facts.md")
    monkeypatch.setattr(src2, "stage_6_generate_strategy", lambda *a, **kw: tmp_path / "strategy.md")

    src2.main()

    assert calls == ["stage0"]


def test_main_writes_processing_log(tmp_path, monkeypatch, make_args):
    args = make_args(tmp_path)
    args.skip_search = True

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: tmp_path / "org.md")
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", lambda *a, **kw: tmp_path / "facts.md")
    monkeypatch.setattr(src2, "stage_6_generate_strategy", lambda *a, **kw: tmp_path / "strategy.md")

    src2.main()

    assert (tmp_path / "_processing" / "processing.log").exists()


def test_main_resumes_from_requested_stage(tmp_path, monkeypatch, make_args):
    args = make_args(tmp_path)
    args.skip_search = True
    args.from_stage = 5

    calls = []

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: calls.append("stage3") or (tmp_path / "org.md"))
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", lambda *a, **kw: calls.append("stage5") or (tmp_path / "facts.md"))
    monkeypatch.setattr(src2, "stage_6_generate_strategy", lambda *a, **kw: calls.append("stage6") or (tmp_path / "strategy.md"))

    src2.main()

    assert calls == ["stage5", "stage6"]


def test_parse_args_respects_explicit_current_dir_workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["orchestrator.py", "Acme", "--workdir", str(tmp_path)])

    args = src2.parse_args()

    assert args.workdir == tmp_path.resolve()


def test_main_reruns_stage1_when_queries_file_is_missing(tmp_path, monkeypatch, make_args):
    args = make_args(tmp_path)
    args.skip_search = False
    args.search_engine = "ddg"

    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    (processing_dir / "completed_stages.json").write_text(json.dumps({"1": True}, indent=2), encoding="utf-8")

    calls = []

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])

    def fake_stage1(*a, **kw):
        calls.append("stage1")
        return [f"query {i}" for i in range(10)]

    def fake_stage2(*a, **kw):
        calls.append("stage2")
        return [tmp_path / "article.md"]

    monkeypatch.setattr(src2, "stage_1_scan_and_queries", fake_stage1)
    monkeypatch.setattr(src2, "stage_2_ddg_search", fake_stage2)
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: tmp_path / "org.md")
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", lambda *a, **kw: tmp_path / "facts.md")
    monkeypatch.setattr(src2, "stage_6_generate_strategy", lambda *a, **kw: tmp_path / "strategy.md")

    src2.main()

    assert calls[:2] == ["stage1", "stage2"]


def test_offline_smoke_pipeline_creates_expected_artifacts(tmp_path, monkeypatch, make_args):
    fixture_dir = Path(__file__).parent / "fixtures" / "acme_workdir"
    shutil.copytree(fixture_dir, tmp_path, dirs_exist_ok=True)

    args = make_args(tmp_path)
    args.skip_search = False
    args.enable_stage_4 = True

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])

    def fake_stage1(*a, **kw):
        return [f"theme {i}" for i in range(1, 6)]

    def fake_stage2(*a, **kw):
        articles_dir = tmp_path / "Materials" / "Articles"
        originals_dir = articles_dir / "Originals"
        originals_dir.mkdir(parents=True, exist_ok=True)
        article = articles_dir / "01 - market.md"
        article.write_text("# Market\n\nSource: https://example.com/article", encoding="utf-8")
        original = originals_dir / "01-01 - example.md"
        original.write_text("[Source](https://example.com/article)\n\nOriginal text", encoding="utf-8")
        return [article]

    def fake_stage3(*a, **kw):
        path = tmp_path / "Org Structure (Hypothesis) TestCo.md"
        path.write_text("# Org Structure\n\nCEO: Jane Roe", encoding="utf-8")
        return path

    def fake_stage4(*a, **kw):
        people_dir = tmp_path / "Materials" / "People"
        people_dir.mkdir(parents=True, exist_ok=True)
        profile = people_dir / "Jane Roe.md"
        profile.write_text("### General Information\n\nCEO", encoding="utf-8")
        return [profile]

    def fake_stage5(*a, **kw):
        analytics_dir = tmp_path / "Analytics"
        analytics_dir.mkdir(parents=True, exist_ok=True)
        path = analytics_dir / "Facts and Figures.md"
        path.write_text("# Facts\n\n**Revenue:** 100", encoding="utf-8")
        return path

    def fake_stage6(*a, **kw):
        path = tmp_path / "Strategy (Hypothesis) TestCo.md"
        path.write_text("# Strategy\n\nWinning Aspiration", encoding="utf-8")
        return path

    monkeypatch.setattr(src2, "stage_1_scan_and_queries", fake_stage1)
    monkeypatch.setattr(src2, "stage_2_claude_web_search", fake_stage2)
    monkeypatch.setattr(src2, "stage_3_org_structure", fake_stage3)
    monkeypatch.setattr(src2, "stage_4_people_profiles", fake_stage4)
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", fake_stage5)
    monkeypatch.setattr(src2, "stage_6_generate_strategy", fake_stage6)

    src2.main()

    assert (tmp_path / "company_overview.md").exists()
    assert (tmp_path / "Materials" / "Articles" / "01 - market.md").exists()
    assert (tmp_path / "Materials" / "Articles" / "Originals" / "01-01 - example.md").exists()
    assert (tmp_path / "Org Structure (Hypothesis) TestCo.md").exists()
    assert (tmp_path / "Materials" / "People" / "Jane Roe.md").exists()
    assert (tmp_path / "Analytics" / "Facts and Figures.md").exists()
    assert (tmp_path / "Strategy (Hypothesis) TestCo.md").exists()

    completed = json.loads((tmp_path / "_processing" / "completed_stages.json").read_text(encoding="utf-8"))
    assert completed == {"1": True, "2": True, "3": True, "4": True, "5": True, "6": True}


def test_offline_smoke_resume_from_stage_4(tmp_path, monkeypatch, make_args):
    fixture_dir = Path(__file__).parent / "fixtures" / "acme_workdir"
    shutil.copytree(fixture_dir, tmp_path, dirs_exist_ok=True)

    processing_dir = tmp_path / "_processing"
    processing_dir.mkdir(parents=True, exist_ok=True)
    (processing_dir / "completed_stages.json").write_text(
        json.dumps({"1": True, "2": True, "3": True}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "Org Structure (Hypothesis) TestCo.md").write_text("# Org Structure\n\nCEO: Jane Roe", encoding="utf-8")

    args = make_args(tmp_path)
    args.skip_search = False
    args.enable_stage_4 = True
    args.from_stage = 4

    calls = []

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: calls.append("stage0") or [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "stage_1_scan_and_queries", lambda *a, **kw: calls.append("stage1") or pytest.fail("stage1 should be skipped"))
    monkeypatch.setattr(src2, "stage_2_claude_web_search", lambda *a, **kw: calls.append("stage2") or pytest.fail("stage2 should be skipped"))
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: calls.append("stage3") or pytest.fail("stage3 should be skipped"))

    def fake_stage4(*a, **kw):
        calls.append("stage4")
        people_dir = tmp_path / "Materials" / "People"
        people_dir.mkdir(parents=True, exist_ok=True)
        profile = people_dir / "Jane Roe.md"
        profile.write_text("### General Information\n\nCEO", encoding="utf-8")
        return [profile]

    def fake_stage5(*a, **kw):
        calls.append("stage5")
        analytics_dir = tmp_path / "Analytics"
        analytics_dir.mkdir(parents=True, exist_ok=True)
        path = analytics_dir / "Facts and Figures.md"
        path.write_text("# Facts\n\n**Revenue:** 100", encoding="utf-8")
        return path

    def fake_stage6(*a, **kw):
        calls.append("stage6")
        path = tmp_path / "Strategy (Hypothesis) TestCo.md"
        path.write_text("# Strategy\n\nWinning Aspiration", encoding="utf-8")
        return path

    monkeypatch.setattr(src2, "stage_4_people_profiles", fake_stage4)
    monkeypatch.setattr(src2, "stage_5_facts_and_figures", fake_stage5)
    monkeypatch.setattr(src2, "stage_6_generate_strategy", fake_stage6)

    src2.main()

    assert calls == ["stage0", "stage4", "stage5", "stage6"]
    completed = json.loads((processing_dir / "completed_stages.json").read_text(encoding="utf-8"))
    assert completed == {"1": True, "2": True, "3": True, "4": True, "5": True, "6": True}


# ── Research substage tests ───────────────────────────────────────────────


def test_download_pdf_saves_file(tmp_path, monkeypatch):
    """download_pdf should write content to dest and return the path."""
    class FakeResponse:
        headers = {"Content-Type": "application/pdf"}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size=65536):
            yield b"%PDF-1.4 fake content"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(core_mod, "requests", type("Req", (), {"get": staticmethod(lambda *a, **kw: FakeResponse())}))
    monkeypatch.setattr(core_mod, "_is_private_url", lambda url: False)

    dest = tmp_path / "pdf" / "test.pdf"
    import logging
    logger = logging.getLogger("test")
    logger.addHandler(logging.NullHandler())

    result = core_mod.download_pdf("https://example.com/report.pdf", dest, logger)

    assert result == dest
    assert dest.exists()
    assert dest.read_bytes() == b"%PDF-1.4 fake content"


def test_download_pdf_rejects_non_pdf(tmp_path, monkeypatch):
    """download_pdf should return None for non-PDF content types."""
    class FakeResponse:
        headers = {"Content-Type": "text/html"}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size=65536):
            yield b"<html></html>"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(core_mod, "requests", type("Req", (), {"get": staticmethod(lambda *a, **kw: FakeResponse())}))
    monkeypatch.setattr(core_mod, "_is_private_url", lambda url: False)

    dest = tmp_path / "test.pdf"
    import logging
    logger = logging.getLogger("test")
    logger.addHandler(logging.NullHandler())

    result = core_mod.download_pdf("https://example.com/page.html", dest, logger)

    assert result is None
    assert not dest.exists()


def test_download_pdf_rejects_private_url(tmp_path, monkeypatch):
    """download_pdf should block private URLs."""
    monkeypatch.setattr(core_mod, "requests", type("Req", (), {"get": staticmethod(lambda *a, **kw: None)}))

    dest = tmp_path / "test.pdf"
    import logging
    logger = logging.getLogger("test")
    logger.addHandler(logging.NullHandler())

    result = core_mod.download_pdf("http://192.168.1.1/secret.pdf", dest, logger)

    assert result is None


def test_download_pdf_handles_redirect_loop(tmp_path, monkeypatch):
    """download_pdf should fail cleanly on redirect loops."""
    class TooManyRedirects(Exception):
        pass

    class FakeRequests:
        @staticmethod
        def get(*args, **kwargs):
            raise TooManyRedirects("redirect loop")

    monkeypatch.setattr(core_mod, "requests", FakeRequests)
    monkeypatch.setattr(core_mod, "_is_private_url", lambda url: False)

    dest = tmp_path / "test.pdf"
    import logging
    logger = logging.getLogger("test")
    logger.addHandler(logging.NullHandler())

    result = core_mod.download_pdf("https://example.com/report.pdf", dest, logger)

    assert result is None
    assert not dest.exists()


def test_stage_r0_discover_ir_downloads_pdfs(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """R0 should call Claude fallback (when DDG finds nothing), parse JSON, and download PDFs."""
    company_dir = tmp_path / "research" / "acme"
    company_dir.mkdir(parents=True)

    response_json = json.dumps([
        {"url": "https://example.com/acme_ar_2024.pdf", "filename": "Acme_AR_2024.pdf",
         "type": "annual_report", "description": "Annual Report 2024"},
        {"url": None, "filename": "Manual.pdf",
         "type": "strategic_doc", "description": "Need manual download"},
    ])

    downloaded_urls = []

    # Disable DDG and requests so deterministic steps find nothing → Claude fallback triggers
    monkeypatch.setattr(stage_mod, "DDGS", None)
    monkeypatch.setattr(stage_mod, "requests", None)

    def fake_call(prompt, *args, **kwargs):
        return response_json

    def fake_download(url, dest, logger):
        downloaded_urls.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("Acme", company_dir, args, silent_logger, prompts_dir)

    assert len(downloaded_urls) == 1
    assert downloaded_urls[0] == "https://example.com/acme_ar_2024.pdf"
    assert any(p.name == "acme_ar_2024.pdf" for p in result)


def test_stage_r0_uses_cached_pdfs(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """R0 should skip download for already-cached PDFs."""
    company_dir = tmp_path / "research" / "acme"
    pdf_dir = company_dir / "pdf"
    pdf_dir.mkdir(parents=True)
    cached = pdf_dir / "Acme_AR_2024.pdf"
    cached.write_bytes(b"%PDF cached")

    response_json = json.dumps([
        {"url": "https://example.com/acme_ar_2024.pdf", "filename": "Acme_AR_2024.pdf",
         "type": "annual_report", "description": "Annual Report 2024"},
    ])

    download_called = {"value": False}

    # Disable DDG and requests so Claude fallback provides the document list
    monkeypatch.setattr(stage_mod, "DDGS", None)
    monkeypatch.setattr(stage_mod, "requests", None)

    def fake_call(prompt, *args, **kwargs):
        return response_json

    def fake_download(url, dest, logger):
        download_called["value"] = True
        return dest

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("Acme", company_dir, args, silent_logger, prompts_dir)

    assert download_called["value"] is False
    assert cached in result


def test_stage_r0_ddg_primary_discovers_direct_document_urls(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """DDG search (now primary, not fallback) should discover direct PDF/docspreview URLs."""
    company_dir = tmp_path / "research" / "ozon"
    company_dir.mkdir(parents=True)

    class FakeDDGS:
        def __init__(self, timeout=30):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def text(self, query, max_results=5):
            return [
                {
                    "href": "https://ir.ozon.com/docspreview?pfn=abc123&dfn=abc123&rfn=Ozon+Financial+Results+2025&dfe=pdf&pfe=pdf",
                    "title": "PDF Viewer",
                    "body": "Financial results presentation",
                },
                {
                    "href": "https://ir.ozon.com/upload/iblock/demo/Ozon_Annual_Report_2024.pdf",
                    "title": "Annual Report 2024 - Ozon",
                    "body": "Latest annual report",
                },
            ]

    downloaded = []
    claude_called = {"value": False}

    def fake_download(url, dest, logger):
        downloaded.append((url, dest.name))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    def fake_call(prompt, *args, **kwargs):
        claude_called["value"] = True
        return None

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)
    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "requests", None)  # Disable SEC/IR-page network calls
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("OZON", company_dir, args, silent_logger, prompts_dir)

    assert len(result) == 2
    assert any(name == "Ozon Financial Results 2025.pdf" for _, name in downloaded)
    assert any(name == "Ozon_Annual_Report_2024.pdf" for _, name in downloaded)


def test_stage_r0_deterministic_first_skips_claude_when_enough_docs(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """When DDG discovers >= 3 documents, Claude should NOT be called."""
    company_dir = tmp_path / "research" / "acme"
    company_dir.mkdir(parents=True)

    class FakeDDGS:
        def __init__(self, timeout=30):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def text(self, query, max_results=5):
            # Title mentions Acme so the broad-fallback pre-filter passes.
            return [
                {"href": f"https://example.com/doc_{i}.pdf", "title": f"Acme Doc {i}", "body": "annual report"}
                for i in range(4)
            ]

    claude_called = {"value": False}

    def fake_call(prompt, *args, **kwargs):
        claude_called["value"] = True
        return None

    def fake_download(url, dest, logger):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "requests", None)
    monkeypatch.setattr(stage_mod, "call_claude", fake_call)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("Acme", company_dir, args, silent_logger, prompts_dir)

    assert claude_called["value"] is False
    assert len(result) >= 3


def test_stage_r0_rejects_non_downloadable_ddg_urls_and_falls_back_to_claude(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Non-downloadable direct links from DDG should not suppress the Claude fallback."""
    company_dir = tmp_path / "research" / "ozon"
    company_dir.mkdir(parents=True)

    class FakeDDGS:
        def __init__(self, timeout=30):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def text(self, query, max_results=5):
            return [
                {"href": f"https://ir.ozon.com/upload/bad_{i}.pdf", "title": f"Bad Doc {i}", "body": "annual report"}
                for i in range(3)
            ]

    claude_called = {"value": False}
    downloaded = []

    def fake_validate(url, logger, timeout=10):
        return "example.com" in url

    def fake_call(prompt, *args, **kwargs):
        claude_called["value"] = True
        return json.dumps([
            {
                "url": "https://example.com/acme_ar_2024.pdf",
                "filename": "Acme_AR_2024.pdf",
                "type": "annual_report",
                "description": "Annual Report 2024",
            }
        ])

    def fake_download(url, dest, logger):
        downloaded.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "requests", object())
    monkeypatch.setattr(stage_mod, "_r0_validate_url", fake_validate)
    monkeypatch.setattr(stage_mod, "call_claude", fake_call)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("OZON", company_dir, args, silent_logger, prompts_dir)

    assert claude_called["value"] is True
    assert downloaded == ["https://example.com/acme_ar_2024.pdf"]
    assert len(result) == 1


def test_stage_r0_known_host_search_uses_targeted_domains(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Known host rules should generate site:-scoped queries for matched companies."""
    company_dir = tmp_path / "research" / "mts_bank"
    company_dir.mkdir(parents=True)

    captured_queries = []

    class FakeDDGS:
        def __init__(self, timeout=30):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def text(self, query, max_results=5):
            captured_queries.append(query)
            if "ir.mtsbank.ru" in query:
                return [
                    {"href": "https://ir.mtsbank.ru/upload/ar_2024.pdf", "title": "Annual Report", "body": ""},
                ]
            return []

    def fake_download(url, dest, logger):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "requests", None)  # Disable deterministic HEAD checks
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: None)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    stage_mod.stage_r0_discover_ir("МТС Банк", company_dir, args, silent_logger, prompts_dir)

    assert any("site:mtsbank.ru" in q for q in captured_queries)


def test_stage_r0_claude_fallback_uses_short_timeout(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Claude fallback in R0 should use the short r0_claude_timeout, not the long 900s timeout."""
    company_dir = tmp_path / "research" / "acme"
    company_dir.mkdir(parents=True)

    captured_timeout = {}

    # Disable DDG so Claude fallback triggers
    monkeypatch.setattr(stage_mod, "DDGS", None)
    # Disable network calls in deterministic/SEC/IR-page steps
    monkeypatch.setattr(stage_mod, "requests", None)

    def fake_call(prompt, *args, **kwargs):
        captured_timeout["value"] = kwargs.get("timeout")
        return json.dumps([])

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)

    args = make_args(tmp_path)
    args.r0_claude_timeout = 90
    stage_mod.stage_r0_discover_ir("Acme", company_dir, args, silent_logger, prompts_dir)

    assert captured_timeout["value"] == 90


def test_stage_r0_meta_routes_latin_ru_companies_correctly(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Latin-named RU companies (OZON, X5, MTS Bank, HeadHunter) must route to RU market sources."""
    for company_name in ("OZON", "X5", "MTS Bank", "HeadHunter"):
        meta = stage_mod._r0_resolve_meta(company_name)
        assert meta is not None, f"No metadata for {company_name}"
        assert meta.market == "RU", f"{company_name} should be RU, got {meta.market}"


def test_stage_r0_meta_us_eu_companies(tmp_path):
    """US/EU companies should have correct market and CIK."""
    for company_name, expected_market in [
        ("Amazon", "US"), ("PayPal", "US"), ("SAP", "EU"), ("ASML", "EU"),
    ]:
        meta = stage_mod._r0_resolve_meta(company_name)
        assert meta is not None, f"No metadata for {company_name}"
        assert meta.market == expected_market, f"{company_name}: expected {expected_market}, got {meta.market}"
        assert meta.cik, f"{company_name} should have CIK"


def test_stage_r0_sec_search_builds_query_for_cik(
    tmp_path, monkeypatch, silent_logger
):
    """SEC search should use CIK from metadata and only accept PDF filings."""
    import types
    captured_urls = []

    class FakeResponse:
        status_code = 200
        def json(self):
            return {
                "filings": {"recent": {
                    "form": ["10-K", "10-Q", "10-K"],
                    "accessionNumber": [
                        "0001018724-25-000001",
                        "0001018724-25-000002",
                        "0001018724-24-000003",
                    ],
                    "primaryDocument": [
                        "amzn-20241231.htm",      # HTML → should be skipped (or CloudFront fallback)
                        "amzn-20250930.htm",       # HTML → should be skipped
                        "amzn-20231231-10k.pdf",   # PDF → should be accepted
                    ],
                }}
            }

    fake_requests = types.SimpleNamespace(
        get=lambda url, **kw: (captured_urls.append(url), FakeResponse())[1],
        head=lambda url, **kw: types.SimpleNamespace(status_code=404, headers={}),
    )
    monkeypatch.setattr(stage_mod, "requests", fake_requests)

    meta = stage_mod._r0_resolve_meta("Amazon")
    docs = stage_mod._r0_sec_search(meta, "Amazon", silent_logger)

    assert len(captured_urls) >= 1
    assert "CIK" in captured_urls[0]
    # Only the .pdf filing should be accepted; .htm ones are skipped
    # (CloudFront fallback also returns 404 in our mock)
    assert len(docs) == 1
    assert docs[0]["url"].endswith(".pdf")


def test_stage_r0_sec_search_skips_html_filings(
    tmp_path, monkeypatch, silent_logger
):
    """SEC search must not return HTML filing pages as document URLs."""
    import types

    class FakeResponse:
        status_code = 200
        def json(self):
            return {
                "filings": {"recent": {
                    "form": ["10-K"],
                    "accessionNumber": ["0001018724-25-000001"],
                    "primaryDocument": ["amzn-20241231.htm"],
                }}
            }

    fake_requests = types.SimpleNamespace(
        get=lambda url, **kw: FakeResponse(),
        head=lambda url, **kw: types.SimpleNamespace(status_code=404, headers={}),
    )
    monkeypatch.setattr(stage_mod, "requests", fake_requests)

    meta = stage_mod._r0_resolve_meta("Amazon")
    docs = stage_mod._r0_sec_search(meta, "Amazon", silent_logger)

    # All filings are HTML, CloudFront fallback returns 404 → no docs
    assert len(docs) == 0


def test_stage_r0_cdn_scoring_ranks_cdn_higher(tmp_path):
    """Documents from known CDN domains should rank higher."""
    docs = [
        {"url": "https://random.com/report.pdf", "type": "annual_report"},
        {"url": "https://q4cdn.com/company/report.pdf", "type": "annual_report"},
        {"url": "https://yastatic.net/company/report.pdf", "type": "presentation"},
    ]
    sorted_docs = stage_mod._r0_score_and_sort(docs)
    # CDN docs should come first
    assert "q4cdn.com" in sorted_docs[0]["url"] or "yastatic.net" in sorted_docs[0]["url"]


def test_stage_r0_ir_page_parse_extracts_pdf_links(
    tmp_path, monkeypatch, silent_logger
):
    """IR page parser should extract PDF links from HTML."""
    import types
    # Must be > 500 chars and have more <a> than <script> tags to pass SPA check
    filler = "<!-- " + "x" * 500 + " -->"
    html = f'''
    <html><body>
    {filler}
    <a href="/docs/annual_report_2024.pdf">Annual Report 2024</a>
    <a href="/docs/presentation_2024.pdf">Investor Presentation 2024</a>
    <a href="/page.html">Not a PDF</a>
    <a href="/about">About us</a>
    </body></html>
    '''

    class FakeResponse:
        status_code = 200
        text = html

    fake_requests = types.SimpleNamespace(
        get=lambda url, **kw: FakeResponse(),
        head=lambda url, **kw: types.SimpleNamespace(status_code=404, headers={}),
    )
    monkeypatch.setattr(stage_mod, "requests", fake_requests)
    monkeypatch.setattr(stage_mod, "_r0_validate_url", lambda url, logger, timeout=10: url.endswith(".pdf"))

    meta = stage_mod._R0Meta("RU", [], ir_pages=["https://company.com/investors/"])
    docs = stage_mod._r0_parse_ir_pages(meta, "TestCo", silent_logger)

    assert len(docs) == 2
    assert all(".pdf" in d["url"] for d in docs)


def test_stage_r0_manual_override_ir_pdf_url(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """--ir-pdf-url should bypass all discovery steps."""
    company_dir = tmp_path / "research" / "acme"
    company_dir.mkdir(parents=True)

    downloaded_urls = []

    def fake_download(url, dest, logger):
        downloaded_urls.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    # Disable all network and Claude
    monkeypatch.setattr(stage_mod, "DDGS", None)
    monkeypatch.setattr(stage_mod, "requests", None)
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: None)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    args.ir_pdf_url = "https://example.com/direct_report.pdf"
    result = stage_mod.stage_r0_discover_ir("Acme", company_dir, args, silent_logger, prompts_dir)

    assert len(downloaded_urls) == 1
    assert downloaded_urls[0] == "https://example.com/direct_report.pdf"


def test_stage_r0_deterministic_urls_validated(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Deterministic URL builder should HEAD-check URLs and use validated ones."""
    import types
    company_dir = tmp_path / "research" / "sap"
    company_dir.mkdir(parents=True)

    validated_urls = []

    class FakeResponse:
        status_code = 200
        headers = {"content-type": "application/pdf"}

    def fake_head(url, **kw):
        validated_urls.append(url)
        return FakeResponse()

    def fake_download(url, dest, logger):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    fake_requests = types.SimpleNamespace(
        head=fake_head,
        get=lambda url, **kw: types.SimpleNamespace(status_code=404, text=""),
    )
    monkeypatch.setattr(stage_mod, "requests", fake_requests)
    monkeypatch.setattr(stage_mod, "DDGS", None)
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: None)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("SAP", company_dir, args, silent_logger, prompts_dir)

    assert len(validated_urls) > 0
    assert any("sap" in url.lower() for url in validated_urls)
    assert len(result) > 0


def test_stage_r0_deterministic_fallback_to_ddg(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """If deterministic URLs are invalid, pipeline should continue to DDG."""
    import types
    company_dir = tmp_path / "research" / "sap"
    company_dir.mkdir(parents=True)

    class FakeDDGS:
        def __init__(self, timeout=30):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def text(self, query, max_results=5):
            return [{"href": "https://sap.com/fallback_report.pdf", "title": "Fallback", "body": ""}]

    # HEAD returns 404 → deterministic fails
    fake_requests = types.SimpleNamespace(
        head=lambda url, **kw: types.SimpleNamespace(status_code=404, headers={}),
        get=lambda url, **kw: types.SimpleNamespace(status_code=404, text=""),
    )
    monkeypatch.setattr(stage_mod, "requests", fake_requests)
    monkeypatch.setattr(stage_mod, "_r0_validate_url", lambda url, logger, timeout=10: url.endswith("fallback_report.pdf"))
    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: None)
    monkeypatch.setattr(stage_mod, "download_pdf",
                        lambda url, dest, logger: (dest.parent.mkdir(parents=True, exist_ok=True),
                                                   dest.write_bytes(b"%PDF"), dest)[-1])

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("SAP", company_dir, args, silent_logger, prompts_dir)

    assert len(result) >= 1


def test_stage_r1_r2_short_doc_converts_all(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """R1-R2 should convert short documents (<= 30 pages) entirely."""
    pdf_file = tmp_path / "short.pdf"
    pdf_file.write_bytes(b"%PDF")
    md_dir = tmp_path / "md"

    monkeypatch.setattr(stage_mod, "_get_pdf_page_count", lambda pdf, logger: 15)

    args = make_args(tmp_path)
    plan = stage_mod.stage_r1_r2_classify_and_pages([pdf_file], md_dir, args, silent_logger, prompts_dir)

    assert len(plan) == 1
    assert plan[0]["page_range"] == "1-15"
    assert plan[0]["cached"] is False


def test_stage_r1_r2_uses_cached_md(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """R1-R2 should skip classification for already-converted MDs."""
    pdf_file = tmp_path / "report.pdf"
    pdf_file.write_bytes(b"%PDF")
    md_dir = tmp_path / "md"
    md_dir.mkdir()
    cached_md = md_dir / "report.md"
    cached_md.write_text("# Cached conversion\n\n" + "Real content with enough text to pass validation. " * 5, encoding="utf-8")

    args = make_args(tmp_path)
    plan = stage_mod.stage_r1_r2_classify_and_pages([pdf_file], md_dir, args, silent_logger, prompts_dir)

    assert len(plan) == 1
    assert plan[0]["cached"] is True
    assert plan[0]["md"] == cached_md


def test_stage_r1_r2_long_doc_calls_claude(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """R1-R2 should call Claude to classify long documents and extract page ranges."""
    pdf_file = tmp_path / "annual_report.pdf"
    pdf_file.write_bytes(b"%PDF")
    md_dir = tmp_path / "md"

    monkeypatch.setattr(stage_mod, "_get_pdf_page_count", lambda pdf, logger: 200)

    classification = json.dumps({
        "doc_type": "annual_report",
        "convert_all": False,
        "page_range": "4-79",
        "rationale": "Strategic content in first 79 pages",
    })

    claude_calls = []

    def fake_call(prompt, *args, **kwargs):
        claude_calls.append(prompt)
        return classification

    monkeypatch.setattr(stage_mod, "call_claude", fake_call)

    args = make_args(tmp_path)
    plan = stage_mod.stage_r1_r2_classify_and_pages([pdf_file], md_dir, args, silent_logger, prompts_dir)

    assert len(plan) == 1
    assert plan[0]["page_range"] == "4-79"
    assert len(claude_calls) == 1


def test_stage_r1_r2_invalid_page_range_falls_back_to_full_conversion(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    pdf_file = tmp_path / "annual_report.pdf"
    pdf_file.write_bytes(b"%PDF")
    md_dir = tmp_path / "md"

    monkeypatch.setattr(stage_mod, "_get_pdf_page_count", lambda pdf, logger: 120)
    monkeypatch.setattr(
        stage_mod,
        "call_claude",
        lambda *a, **kw: json.dumps({
            "doc_type": "annual_report",
            "convert_all": False,
            "page_range": "0-999",
            "rationale": "bad range",
        }),
    )

    args = make_args(tmp_path)
    plan = stage_mod.stage_r1_r2_classify_and_pages([pdf_file], md_dir, args, silent_logger, prompts_dir)

    assert plan[0]["page_range"] == "1-120"


def test_stage_r0_truncates_to_six_documents(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    company_dir = tmp_path / "research" / "acme"
    company_dir.mkdir(parents=True)

    response_json = json.dumps([
        {"url": f"https://example.com/doc_{i}.pdf", "filename": f"Doc_{i}.pdf", "type": "annual_report", "description": f"Doc {i}"}
        for i in range(8)
    ])
    downloads = []

    # Disable DDG and requests so Claude fallback provides 8 docs (should be truncated to 6)
    monkeypatch.setattr(stage_mod, "DDGS", None)
    monkeypatch.setattr(stage_mod, "requests", None)
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: response_json)
    monkeypatch.setattr(
        stage_mod,
        "download_pdf",
        lambda url, dest, logger: downloads.append(dest.name) or dest,
    )

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir("Acme", company_dir, args, silent_logger, prompts_dir)

    assert len(downloads) == 6
    assert len(result) == 6


def test_stage_r3_converts_uncached_and_skips_cached(tmp_path, monkeypatch, make_args, silent_logger):
    """R3 should convert uncached items and pass through cached ones."""
    cached_md = tmp_path / "md" / "cached.md"
    cached_md.parent.mkdir(parents=True)
    cached_md.write_text("# Cached", encoding="utf-8")

    uncached_pdf = tmp_path / "new.pdf"
    uncached_pdf.write_bytes(b"%PDF")
    uncached_md = tmp_path / "md" / "new.md"

    plan = [
        {"pdf": tmp_path / "cached.pdf", "md": cached_md, "page_range": "1-10", "cached": True},
        {"pdf": uncached_pdf, "md": uncached_md, "page_range": "1-50", "cached": False},
    ]

    def fake_convert(pdf, md, pages, logger, model="sonnet", pdf_converter=None):
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(f"# Converted {pdf.name}", encoding="utf-8")
        return md

    monkeypatch.setattr(stage_mod, "convert_pdf_pages", fake_convert)

    args = make_args(tmp_path)
    result = stage_mod.stage_r3_convert(plan, args, silent_logger)

    assert len(result) == 2
    assert cached_md in result
    assert uncached_md in result
    assert uncached_md.read_text().startswith("# Converted")


def test_stage_r4_copies_md_to_workdir(tmp_path, make_args, silent_logger):
    """External research_dir should be mirrored into workdir with pdf/ and md/ subdirs."""
    pdf_dir = tmp_path / "source" / "pdf"
    md_dir = tmp_path / "source" / "md"
    pdf_dir.mkdir(parents=True)
    md_dir.mkdir(parents=True)
    pdf1 = pdf_dir / "report.pdf"
    pdf1.write_bytes(b"%PDF-report")
    md1 = md_dir / "report.md"
    md1.write_text("# Report", encoding="utf-8")
    md2 = md_dir / "presentation.md"
    md2.write_text("# Presentation", encoding="utf-8")

    args = make_args(tmp_path)
    args.research_dir = tmp_path / "external_research"

    core_mod.record_source(tmp_path, url="https://example.com/report.pdf", local_path=pdf1, document_type="annual_report")

    result = stage_mod.stage_r4_copy_to_workdir([md1, md2], [pdf1], "acme", args, silent_logger)

    assert len(result) == 2
    dest_dir = tmp_path / "Materials" / "IR Research" / "acme"
    assert (dest_dir / "pdf" / "report.pdf").exists()
    assert (dest_dir / "md" / "report.md").exists()
    assert (dest_dir / "md" / "presentation.md").exists()
    assert (dest_dir / "md" / "report.md").read_text() == "# Report"

    data = core_mod._load_sources(tmp_path)
    assert data["files"][0]["local_path"] == "Materials/IR Research/acme/pdf/report.pdf"


def test_run_research_substage_creates_target_dir_when_missing(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """run_research_substage should create and process the target company directory when missing."""
    args = make_args(tmp_path)
    args.research_dir = tmp_path / "nonexistent"
    processed = []

    def fake_r0(company, company_dir, args, logger, prompts_dir):
        processed.append((company, company_dir.exists()))
        return []

    monkeypatch.setattr(stage_mod, "stage_r0_discover_ir", fake_r0)

    result = stage_mod.run_research_substage(args, silent_logger, prompts_dir)

    assert result == []
    assert processed == [(args.company, True)]


def test_run_research_substage_filters_companies(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """run_research_substage should respect --research-companies filter."""
    research_dir = tmp_path / "research"
    (research_dir / "acme").mkdir(parents=True)
    (research_dir / "globex").mkdir(parents=True)
    (research_dir / "company_summaries").mkdir(parents=True)

    processed = []

    def fake_r0(company, company_dir, args, logger, prompts_dir):
        processed.append(company)
        return []

    monkeypatch.setattr(stage_mod, "stage_r0_discover_ir", fake_r0)

    args = make_args(tmp_path)
    args.research_dir = research_dir
    args.research_companies = ["acme"]

    stage_mod.run_research_substage(args, silent_logger, prompts_dir)

    assert processed == ["acme"]


def test_run_research_substage_end_to_end(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    """Full R0-R4 flow should produce MD files in workdir."""
    research_dir = tmp_path / "research"
    company_dir = research_dir / "acme"
    pdf_dir = company_dir / "pdf"
    pdf_dir.mkdir(parents=True)

    pdf_file = pdf_dir / "Acme_AR.pdf"
    pdf_file.write_bytes(b"%PDF")

    def fake_r0(company, cdir, args, logger, pdir):
        return [pdf_file]

    def fake_r1r2(pdfs, md_dir, args, logger, pdir, **kwargs):
        md_path = md_dir / "Acme_AR.md"
        return [{"pdf": pdf_file, "md": md_path, "page_range": "1-10", "cached": False}]

    def fake_r3(plan, args, logger):
        for item in plan:
            item["md"].parent.mkdir(parents=True, exist_ok=True)
            item["md"].write_text("# Annual Report", encoding="utf-8")
        return [item["md"] for item in plan]

    monkeypatch.setattr(stage_mod, "stage_r0_discover_ir", fake_r0)
    monkeypatch.setattr(stage_mod, "stage_r1_r2_classify_and_pages", fake_r1r2)
    monkeypatch.setattr(stage_mod, "stage_r3_convert", fake_r3)

    args = make_args(tmp_path, company="acme")
    args.research_dir = research_dir

    result = stage_mod.run_research_substage(args, silent_logger, prompts_dir)

    assert len(result) == 1
    dest = tmp_path / "Materials" / "IR Research" / "acme" / "md" / "Acme_AR.md"
    dest_pdf = tmp_path / "Materials" / "IR Research" / "acme" / "pdf" / "Acme_AR.pdf"
    assert dest.exists()
    assert dest_pdf.exists()
    assert dest.read_text() == "# Annual Report"


def test_main_research_only_exits_early(tmp_path, monkeypatch, make_args):
    """--research-only should skip the main pipeline stages."""
    args = make_args(tmp_path)
    args.research_only = True
    args.skip_search = True
    args.research_dir = tmp_path / "research"

    calls = []

    monkeypatch.setattr(src2, "parse_args", lambda: args)
    monkeypatch.setattr(src2, "convert_documents", lambda *a, **kw: [])
    monkeypatch.setattr(src2, "run_research_substage", lambda *a, **kw: calls.append("research") or [])
    monkeypatch.setattr(src2, "stage_3_org_structure", lambda *a, **kw: calls.append("stage3"))

    src2.main()

    assert "research" in calls  # research substage runs (dir is auto-created)
    assert "stage3" not in calls  # main pipeline should not run in --research-only


# ── Fix regression tests ──────────────────────────────────────────────────


def test_run_research_substage_defaults_to_target_company_only(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Without --research-companies, only the directory matching args.company is processed."""
    research_dir = tmp_path / "research"
    (research_dir / "acme").mkdir(parents=True)
    (research_dir / "globex").mkdir(parents=True)  # other company — must be ignored

    processed = []

    def fake_r0(company, company_dir, args, logger, pdir):
        processed.append(company)
        return []

    monkeypatch.setattr(stage_mod, "stage_r0_discover_ir", fake_r0)

    args = make_args(tmp_path, company="acme")
    args.research_dir = research_dir
    args.research_companies = None

    stage_mod.run_research_substage(args, silent_logger, prompts_dir)

    assert processed == ["acme"], f"Expected only 'acme', got {processed}"


def test_run_research_substage_includes_standalone_md_files(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir
):
    """Manually placed md/ files with no corresponding PDF are copied to workdir via R4."""
    research_dir = tmp_path / "research"
    company_dir = research_dir / "acme"
    md_dir = company_dir / "md"
    md_dir.mkdir(parents=True)

    standalone = md_dir / "Acme_Presentation.md"
    standalone.write_text("# Investor Presentation", encoding="utf-8")

    def fake_r0(company, cdir, args, logger, pdir):
        return []  # no PDFs

    monkeypatch.setattr(stage_mod, "stage_r0_discover_ir", fake_r0)

    args = make_args(tmp_path, company="acme")
    args.research_dir = research_dir
    args.research_companies = None

    result = stage_mod.run_research_substage(args, silent_logger, prompts_dir)

    assert len(result) == 1
    dest = tmp_path / "Materials" / "IR Research" / "acme" / "md" / "Acme_Presentation.md"
    assert dest.exists()
    assert dest.read_text() == "# Investor Presentation"


def test_collect_materials_includes_analytics_dir(tmp_path):
    """Analytics/ directory must be included in the corpus so Stage 6 sees Stage 5 output."""
    analytics_dir = tmp_path / "Analytics"
    analytics_dir.mkdir()
    facts_file = analytics_dir / "Facts and Figures.md"
    facts_file.write_text("**Revenue:** 100", encoding="utf-8")
    other_file = tmp_path / "notes.md"
    other_file.write_text("notes", encoding="utf-8")

    files = core_mod.collect_materials(tmp_path)
    names = [p.name for p in files]

    assert "Facts and Figures.md" in names, "Analytics/ should be included in corpus"


def test_lang_suffix_preserve_headings_keeps_english_headings():
    """lang_suffix_preserve_headings must instruct Claude to preserve English headings."""
    ru_instr = core_mod.lang_suffix_preserve_headings("ru")
    assert "Russian" in ru_instr
    assert "English" in ru_instr

    en_instr = core_mod.lang_suffix_preserve_headings("en")
    assert en_instr == ""


# ── Tests for citation post-processing ─────────────────────────────────────


def test_postprocess_citations_converts_src_tags():
    """Leftover [SRC:] tags must be converted to [^N] footnotes."""
    import logging
    logger = logging.getLogger("test_pp")
    logger.handlers = [logging.NullHandler()]

    text = "ROE 25% [SRC: strategy.md, стр. 5, DIRECT]\nAI [SRC: news.md, INDIRECT]"
    result = stage_mod._postprocess_citations(text, logger)

    assert "[^1]" in result
    assert "[^2]" in result
    assert "[SRC:" not in result
    # Verify footnote definitions have correct format for Stage 7 parser
    assert "`strategy.md`" in result
    assert "`news.md`" in result
    assert "[DECLARED]" in result
    assert "[INFERRED]" in result


def test_postprocess_citations_noop_when_proper_footnotes():
    """If Claude already produced [^N] with definitions, no changes."""
    import logging
    logger = logging.getLogger("test_pp2")
    logger.handlers = [logging.NullHandler()]

    text = "Fact[^1]\n\n[^1]: [DECLARED] `file.md`, стр. 5 — desc"
    result = stage_mod._postprocess_citations(text, logger)
    assert result == text


def test_postprocess_citations_adds_stubs_for_orphan_refs():
    """Orphan [^N] refs without definitions get stub definitions."""
    import logging
    logger = logging.getLogger("test_pp3")
    logger.handlers = [logging.NullHandler()]

    text = "Fact[^1] and more[^2]\n\n[^1]: [DECLARED] `file.md`, стр. 5"
    result = stage_mod._postprocess_citations(text, logger, language="en")
    assert "[^2]: source not specified" in result
    assert "## Sources" in result


def test_postprocess_citations_footnotes_parseable_by_stage7():
    """Footnotes from _postprocess_citations must be parseable by parse_strategy_citations."""
    import logging
    logger = logging.getLogger("test_pp4")
    logger.handlers = [logging.NullHandler()]

    text = "## 1. WINNING ASPIRATION\nROE 25% [SRC: strategy.md, стр. 5, DIRECT]\n## 3. HOW TO WIN\nExpansion [SRC: article.md, INDIRECT]"
    result = stage_mod._postprocess_citations(text, logger)

    parsed = core_mod.parse_strategy_citations(result)
    assert len(parsed["footnotes"]) == 2
    assert parsed["footnotes"][1]["files"] == ["strategy.md"]
    assert parsed["footnotes"][1]["evidence"] == "declared"
    assert parsed["footnotes"][1]["has_location"] is True
    assert parsed["footnotes"][2]["files"] == ["article.md"]
    assert parsed["footnotes"][2]["evidence"] == "inferred"


def test_postprocess_citations_normalizes_src_path_to_basename():
    import logging
    logger = logging.getLogger("test_pp_path")
    logger.handlers = [logging.NullHandler()]

    text = "Growth [SRC: Materials/Articles/report.md, строки 8-12, DIRECT]"
    result = stage_mod._postprocess_citations(text, logger)

    assert "`report.md`" in result
    assert "Materials/Articles/report.md" not in result


def test_parse_strategy_citations_normalizes_relative_paths():
    parsed = core_mod.parse_strategy_citations(
        "## 1. WINNING ASPIRATION\nClaim[^1]\n\n[^1]: [SUPPORTED] `Materials/Articles/report.md`, строки 8-12"
    )

    assert parsed["footnotes"][1]["files"] == ["report.md"]


def test_repair_citation_artifact_retries_with_cited_files_only(
    tmp_path, monkeypatch, make_args, silent_logger,
):
    report = tmp_path / "Materials" / "Articles" / "report.md"
    report.parent.mkdir(parents=True)
    report.write_text("line 1\nline 2\nline 3\n", encoding="utf-8")
    other = tmp_path / "other.md"
    other.write_text("unused\n", encoding="utf-8")

    captured = {}

    def fake_call_with_files(prompt, file_paths, *args, **kwargs):
        captured["files"] = [p.name for p in file_paths]
        return "Fact[^1]\n\n## Sources\n[^1]: `report.md`, строки 1-2"

    monkeypatch.setattr(stage_mod, "call_claude_with_files", fake_call_with_files)

    repaired, ok, issues = stage_mod._repair_citation_artifact(
        "Fact[^1]\n\n## Sources\n[^1]: `Materials/Articles/report.md`",
        args=make_args(tmp_path),
        logger=silent_logger,
        materials=[report, other],
    )

    assert ok is True
    assert issues == []
    assert captured["files"] == ["report.md"]
    assert "`report.md`, строки 1-2" in repaired


def test_validate_citation_artifact_requires_location_and_evidence():
    ok, issues = core_mod.validate_citation_artifact(
        "Fact[^1]\n\n[^1]: [DECLARED] `file.md`, стр. 5",
        require_evidence=True,
    )
    assert ok is True
    assert issues == []

    ok, issues = core_mod.validate_citation_artifact(
        "Fact[^1]\n\n[^1]: `file.md`",
        require_evidence=True,
    )
    assert ok is False
    assert any("missing page/slide/line location" in issue for issue in issues)
    assert any("missing an evidence marker" in issue for issue in issues)


# ── Tests for sources.json and record_source ───────────────────────────────


def test_record_source_multi_url_same_file(tmp_path):
    """Multiple URLs for the same file should create separate entries."""
    article = tmp_path / "article.md"
    core_mod.record_source(tmp_path, url="https://a.com/1", local_path=article, source_tier=3)
    core_mod.record_source(tmp_path, url="https://b.com/2", local_path=article, source_tier=2)
    core_mod.record_source(tmp_path, url="https://c.com/3", local_path=article, source_tier=4)

    data = core_mod._load_sources(tmp_path)
    assert len(data["files"]) == 3
    urls = {e["url"] for e in data["files"]}
    assert urls == {"https://a.com/1", "https://b.com/2", "https://c.com/3"}


def test_record_source_same_url_updates(tmp_path):
    """Re-recording the same (local_path, url) should update, not duplicate."""
    article = tmp_path / "article.md"
    core_mod.record_source(tmp_path, url="https://a.com/1", local_path=article, source_tier=3)
    core_mod.record_source(tmp_path, url="https://a.com/1", local_path=article, source_tier=2, title="Updated")

    data = core_mod._load_sources(tmp_path)
    assert len(data["files"]) == 1
    assert data["files"][0]["title"] == "Updated"
    assert data["files"][0]["source_tier"] == 2


def test_record_source_tier_auto_assignment(tmp_path):
    """source_tier should auto-assign from document_type when not provided."""
    f = tmp_path / "doc.md"
    core_mod.record_source(tmp_path, url="https://x.com", local_path=f, document_type="annual_report")
    data = core_mod._load_sources(tmp_path)
    assert data["files"][0]["source_tier"] == 1


def test_record_source_published_year_explicit(tmp_path):
    """Explicit published_year should be used over heuristic."""
    f = tmp_path / "doc.md"
    core_mod.record_source(tmp_path, url="https://x.com/no-year", local_path=f, published_year=2025)
    data = core_mod._load_sources(tmp_path)
    assert data["files"][0]["published_year"] == 2025


def test_stage2_claude_records_per_source_tiers(tmp_path, monkeypatch, make_args, silent_logger, prompts_dir):
    article = """# Theme

## Sources
- [T1] [IR Presentation](https://company.com/ir.pdf) — official
- [T3] [Interview](https://media.com/interview) — media

<!-- source_tier: 1 -->
""" + ("x" * 250)

    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **kw: article)
    monkeypatch.setattr(stage_mod, "save_original_pages", lambda *a, **kw: None)

    args = make_args(tmp_path)
    result = stage_mod.stage_2_claude_web_search(["theme one"], args, silent_logger, prompts_dir)

    assert result is not None
    data = core_mod._load_sources(tmp_path)
    tiers_by_url = {entry["url"]: entry["source_tier"] for entry in data["files"]}
    assert tiers_by_url["https://company.com/ir.pdf"] == 1
    assert tiers_by_url["https://media.com/interview"] == 3


# ── Tests for Stage 7 confidence scoring ───────────────────────────────────


def test_parse_strategy_citations_russian_sections():
    """Stage 7 parser must recognize Russian section headings."""
    strategy = """
## 1. WINNING ASPIRATION (АМБИЦИЯ ПОБЕДЫ)
Text[^1]
## 2. ГДЕ ИГРАТЬ
Text[^2]
## 3. КАК ПОБЕЖДАТЬ
Text[^3]
## 6. СТРАТЕГИЧЕСКИЕ ПРИОРИТЕТЫ ПО НАПРАВЛЕНИЯМ
Text[^4]
## 7. РЫНОЧНЫЙ КОНТЕКСТ И ТРЕНДЫ
Text[^5]
## 8. КЛЮЧЕВЫЕ РИСКИ И ВЫЗОВЫ
Text[^6]

[^1]: [DECLARED] `a.md`, стр. 1
[^2]: [DECLARED] `b.md`, стр. 2
[^3]: [SUPPORTED] `c.md`, стр. 3
[^4]: [DECLARED] `d.md`, стр. 4
[^5]: [SUPPORTED] `e.md`, стр. 5
[^6]: [INFERRED] `f.md`
"""
    parsed = core_mod.parse_strategy_citations(strategy)
    section_names = set(parsed["sections"].keys())
    assert "winning_aspiration" in section_names
    assert "where_to_play" in section_names
    assert "how_to_win" in section_names
    assert "strategic_priorities" in section_names
    assert "market_context" in section_names
    assert "risks" in section_names
    assert len(section_names) == 6


def test_score_confidence_uses_tiers():
    """Confidence scorer must use source_tier from sources.json."""
    strategy = """
## 1. WINNING ASPIRATION
ROE target[^1]

[^1]: [DECLARED] `strategy.md`, стр. 5 — ROE
"""
    parsed = core_mod.parse_strategy_citations(strategy)

    # With tier 1 source
    sources_t1 = {"files": [{"filename": "strategy.md", "source_tier": 1, "domain": "company.com",
                              "document_type": "strategic_doc", "published_year": 2025}]}
    scores_t1 = core_mod.score_confidence(parsed, sources_t1, current_year=2025)

    # With tier 4 source
    sources_t4 = {"files": [{"filename": "strategy.md", "source_tier": 4, "domain": "blog.com",
                              "document_type": "secondary", "published_year": 2025}]}
    scores_t4 = core_mod.score_confidence(parsed, sources_t4, current_year=2025)

    assert scores_t1["sections"]["winning_aspiration"]["score"] > scores_t4["sections"]["winning_aspiration"]["score"]


def test_score_confidence_corroboration_without_source_lookup():
    """Corroboration must count unique files even when not in source_lookup."""
    strategy = """
## 1. WINNING ASPIRATION
ROE[^1] growth[^2]

[^1]: [DECLARED] `file_a.md`, стр. 1
[^2]: [SUPPORTED] `file_b.md`, стр. 2
"""
    parsed = core_mod.parse_strategy_citations(strategy)
    # Empty sources — files won't match lookup
    scores = core_mod.score_confidence(parsed, {"files": []}, current_year=2025)
    section = scores["sections"]["winning_aspiration"]
    # Should still have unique_domains > 0 from filename proxy
    assert section["unique_domains"] >= 2


# ── R0 broad-fallback candidate pre-filter ───────────────────────────────────


def test_r0_distinctive_tokens_strips_generic_suffixes_and_transliterates():
    """Generic banking/legal suffixes are dropped; Cyrillic tokens get a Latin form."""
    tokens = stage_mod._r0_distinctive_tokens("Точка Банк")
    assert "точка" in tokens
    assert "tochka" in tokens
    # "банк" is in _GENERIC_NAME_TOKENS and must NOT be a distinctive matcher,
    # otherwise any random bank PDF would pass the pre-filter.
    assert "банк" not in tokens
    assert "bank" not in tokens


def test_r0_distinctive_tokens_handles_punctuation_in_company_name():
    """Regression: ``.split()`` would have returned punctuated tokens like 'acme,'
    that can't match haystacks where the comma is absent. The regex tokenizer
    strips punctuation so 'Acme, Inc.' yields a clean 'acme' that actually matches."""
    tokens = stage_mod._r0_distinctive_tokens("Acme, Inc.")
    assert "acme" in tokens
    # Periods/commas must NOT survive into the token set.
    assert "acme," not in tokens
    assert "inc." not in tokens
    # Same for Cyrillic with stray punctuation.
    tokens_ru = stage_mod._r0_distinctive_tokens("Точка, Банк.")
    assert "точка" in tokens_ru
    assert "точка," not in tokens_ru


def test_r0_distinctive_tokens_falls_open_for_pure_generic_names():
    """If the entire name is just generic tokens (e.g., 'Bank'), don't return empty —
    fall back to short tokens so the post-download check is still the safety net."""
    tokens = stage_mod._r0_distinctive_tokens("Bank")
    # Falls back to ≥3-char tokens since no distinctive ones survived.
    assert tokens == {"bank"}


def test_r0_candidate_mentions_company_filters_unrelated_competitor_pdf():
    """The Точка-Банк failure mode: DDG returns an MTS / Ren-Credit / Avtodom
    presentation as 'related'. Pre-filter must reject these *before* download."""
    company = "Точка Банк"
    # MTS Q2 results — title and body are about MTS, not Точка.
    text = "PDF Viewer 220818mts_finansovye_itogi_2_kvartala_prezentaciya финансовые итоги МТС"
    assert stage_mod._r0_candidate_mentions_company(text, company) is False
    # Ren-Credit presentation — same story.
    assert stage_mod._r0_candidate_mentions_company(
        "rencredit-presentation.pdf annual report ренкредит", company,
    ) is False


def test_r0_candidate_mentions_company_accepts_cyrillic_and_latin_forms():
    company = "Точка Банк"
    # Full Cyrillic name appears verbatim.
    assert stage_mod._r0_candidate_mentions_company(
        "Точка Банк представляет годовой отчёт", company,
    ) is True
    # Latin transliteration of the distinctive token (real-world: tochka.com URL).
    assert stage_mod._r0_candidate_mentions_company(
        "https://tochka.com/about/investor-day-2024.pdf",  company,
    ) is True
    # Distinctive Cyrillic token alone.
    assert stage_mod._r0_candidate_mentions_company(
        "Презентация компании точка для инвесторов", company,
    ) is True


def test_r0_candidate_mentions_company_for_pure_generic_name():
    """Pure-generic names ('Bank') still require the generic token in the snippet —
    no full fall-open. Conservative; the post-download check catches the rest."""
    assert stage_mod._r0_candidate_mentions_company("we sell groceries", "Bank") is False
    assert stage_mod._r0_candidate_mentions_company("Bank of England report", "Bank") is True


def test_r0_broad_ddg_pre_filter_rejects_unrelated_candidates_before_download(
    tmp_path, monkeypatch, make_args, silent_logger, prompts_dir,
):
    """End-to-end regression for the Точка-Банк failure mode.

    DDG returns 3 unrelated PDFs (MTS, Ren-Credit, Avtodom) plus 1 related Точка PDF.
    With the pre-filter:
      - the 3 unrelated must NOT be downloaded;
      - the 1 related must be downloaded;
      - the unrelated also must NOT count toward the documents-found threshold,
        so Claude fallback can still trigger if the related count is low.
    """
    company = "Точка Банк"
    company_dir = tmp_path / "research" / "tochka"
    company_dir.mkdir(parents=True)

    class FakeDDGS:
        def __init__(self, timeout=30): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def text(self, query, max_results=5):
            return [
                # Unrelated competitors — title/body/URL contain no Точка/tochka token.
                {
                    "href": "https://example.com/220818mts_finansovye_itogi.pdf",
                    "title": "PDF Viewer 220818",
                    "body": "финансовые итоги МТС 2 квартал",
                },
                {
                    "href": "https://example.com/rencredit-presentation.pdf",
                    "title": "Rencredit Presentation",
                    "body": "annual report ренкредит",
                },
                {
                    "href": "https://example.com/avtodom-investor-presentation.pdf",
                    "title": "Avtodom Investor Day 2024",
                    "body": "автодом презентация для инвесторов",
                },
                # Genuinely related — Latin transliteration in URL must trigger a match.
                {
                    "href": "https://tochka.com/ir/tochka-bank-investor-day-2024.pdf",
                    "title": "Tochka Bank Investor Day 2024",
                    "body": "annual presentation for МСБ segment",
                },
            ]

    downloaded: list[str] = []

    def fake_download(url, dest, logger):
        downloaded.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF")
        return dest

    # Stub the post-download cover-page heuristic so we can assert pre-filter
    # behaviour in isolation (the Tochka PDF doesn't have a real cover here).
    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "requests", None)
    monkeypatch.setattr(stage_mod, "download_pdf", fake_download)
    monkeypatch.setattr(stage_mod, "_quick_relevance_check", lambda *a, **k: True)
    # Don't let Claude fallback fabricate extra docs in this test.
    monkeypatch.setattr(stage_mod, "call_claude", lambda *a, **k: None)

    args = make_args(tmp_path)
    result = stage_mod.stage_r0_discover_ir(company, company_dir, args, silent_logger, prompts_dir)

    # Only the genuinely related URL must be downloaded.
    assert len(downloaded) == 1
    assert "tochka.com" in downloaded[0]
    # And the unrelated MTS/Rencredit/Avtodom PDFs never reach the disk.
    assert not any("mts_finansovye" in url for url in downloaded)
    assert not any("rencredit" in url for url in downloaded)
    assert not any("avtodom" in url for url in downloaded)
    assert len(result) == 1


def test_r0_broad_ddg_pre_filter_does_not_apply_to_known_host_search(
    tmp_path, monkeypatch, make_args, silent_logger,
):
    """Targeted ``site:`` queries (known-host / market-specific) skip the pre-filter:
    those sources are already constrained, so a generic-titled PDF on a known IR
    domain is presumed relevant. Regression to make sure we didn't accidentally
    apply the broad-fallback gate to targeted searches."""
    company = "OZON"

    class FakeDDGS:
        def __init__(self, timeout=30): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def text(self, query, max_results=5):
            # Title doesn't mention OZON — would be rejected if pre-filter were active.
            return [{
                "href": "https://ir.example.com/upload/Q1_2025.pdf",
                "title": "Q1 2025 Results",
                "body": "First quarter results",
            }]

    monkeypatch.setattr(stage_mod, "DDGS", FakeDDGS)
    monkeypatch.setattr(stage_mod, "requests", None)
    monkeypatch.setattr(stage_mod, "_r0_validate_url", lambda *a, **k: True)

    # Build a metadata stub with a known host — exercises _r0_known_host_search,
    # which calls _r0_ddg_search_urls WITHOUT require_company_match.
    args = make_args(tmp_path)
    meta = stage_mod._R0Meta(market="US", known_hosts=["ir.example.com"])
    docs = stage_mod._r0_known_host_search(company, meta, args, silent_logger)
    # Result accepted despite no OZON mention in title/body (URL has "ir.example.com",
    # which doesn't contain "ozon" either) — proving the pre-filter is OFF here.
    assert len(docs) >= 1
