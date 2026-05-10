import argparse
import logging
import sys
import types
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import core_support as core_mod  # noqa: E402
import orchestrator as src2  # noqa: E402
import stages as stage_mod  # noqa: E402

# Mock fitz (PyMuPDF) if not installed so that pdf_to_md_claude can be imported in tests
if "fitz" not in sys.modules:
    sys.modules["fitz"] = types.ModuleType("fitz")

import pdf_to_md_claude as pdf_mod  # noqa: E402


@pytest.fixture
def prompts_dir() -> Path:
    return PROJECT_ROOT / "prompts"


@pytest.fixture
def silent_logger() -> logging.Logger:
    logger = logging.getLogger("test_copilot2")
    logger.handlers = []
    logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.CRITICAL)
    return logger


@pytest.fixture
def make_args():
    def _make_args(
        workdir: Path,
        *,
        company: str = "TestCo",
        search_engine: str = "claude",
        model: str | None = None,
    ):
        args = argparse.Namespace(
            company=company,
            parent_company=None,
            workdir=workdir,
            processing_dir=workdir / "_processing",
            skip_search=False,
            search_engine=search_engine,
            enable_stage_4=False,
            auto_delete_profiles=False,
            language="en",
            model=model,
            quality="optimal",
            timeout=60,
            context=None,
            max_articles=5,
            clean=False,
            debug=False,
            from_stage=0,
            pdf_converter=None,
            research_dir=workdir / "Materials" / "IR Research",
            research_companies=None,
            research_only=False,
            max_context_chars=src2.MAX_CONTEXT_CHARS,
            chunk_size=src2.CHUNK_SIZE,
            research_workers=src2.RESEARCH_THREADS,
            download_workers=src2.DOWNLOAD_THREADS,
            future_timeout=src2.FUTURE_TIMEOUT,
            http_max_bytes=src2.HTTP_MAX_BYTES,
            search_results_per_query=src2.SEARCH_RESULTS_PER_QUERY,
            pass1_workers=3,
            stage4_workers=2,
            stage4_min_local_files=3,
            skip_research=False,
            r0_claude_timeout=120,
            ir_domain=None,
            ir_url=None,
            ir_pdf_url=None,
            no_consistency_review=True,  # tests bypass Stage 8a unless they opt in
            strict_consistency=False,
            accept_high_severity=False,
            review_stage_5=False,
        )
        args.processing_dir.mkdir(parents=True, exist_ok=True)
        return args

    return _make_args
