#!/usr/bin/env python3
"""
Shared support layer for Strategy Research CoPilot 2.0.

This module holds constants, Claude I/O helpers, corpus handling, conversion,
resume state, and lightweight contract validation.
"""

import ipaddress
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from argparse import Namespace
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

QualityTask = Literal[
    "query", "relevance", "research", "extract", "extract_strategy",
    "synthesize", "synthesize_strategy", "select", "profile",
]

try:
    from ddgs import DDGS
except ImportError:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        DDGS = None

try:
    import trafilatura
except ImportError:
    trafilatura = None

try:
    import requests
except ImportError:
    requests = None

try:
    import pypandoc
except ImportError:
    pypandoc = None



def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


CLAUDE_TIMEOUT = _env_int("CLAUDE_TIMEOUT", 600)
MAX_ARTICLES = _env_int("MAX_ARTICLES", 15)
SEARCH_RESULTS_PER_QUERY = _env_int("SEARCH_RESULTS_PER_QUERY", 5)
DOWNLOAD_THREADS = _env_int("DOWNLOAD_THREADS", 5)
RESEARCH_THREADS = _env_int("RESEARCH_THREADS", 3)
FUTURE_TIMEOUT = _env_int("FUTURE_TIMEOUT", 60)
MAX_CONTEXT_CHARS = _env_int("MAX_CONTEXT_CHARS", 100_000)
CHUNK_SIZE = _env_int("CHUNK_SIZE", 160_000)
HTTP_MAX_BYTES = _env_int("HTTP_MAX_BYTES", 2_000_000)
ARTICLE_PROMPT_TEXT_LIMIT = _env_int("ARTICLE_PROMPT_TEXT_LIMIT", 30_000)
PDF_CONVERSION_TIMEOUT = _env_int("PDF_CONVERSION_TIMEOUT", 600)
PDF_CONVERSION_MAX_RETRIES = _env_int("PDF_CONVERSION_MAX_RETRIES", 3)
PDF_CONVERSION_RETRY_DELAY = _env_int("PDF_CONVERSION_RETRY_DELAY", 15)
STAGE_4_PROFILE_MIN_CHARS = _env_int("STAGE_4_PROFILE_MIN_CHARS", 1_500)

_CITATION_FILENAME_PATTERN = re.compile(r"`([^`]+\.md)`")
_CITATION_EVIDENCE_PATTERN = re.compile(r"\[(DECLARED|SUPPORTED|INFERRED)\]", re.IGNORECASE)
_CITATION_LOCATION_PATTERN = re.compile(
    r"(?:стр(?:\.|аниц[аы]?|ок(?:а|и)?)?|слайд(?:ы)?|page(?:s)?|slide(?:s)?|line(?:s)?)\s*[:.]?\s*\d+",
    re.IGNORECASE,
)

_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

PROJECT_METADATA_FILENAMES = {
    "README.md",
    "MIGRATION.md",
    "requirements.txt",
    "orchestrator.py",
    "AGENTS.md",
}

_QUALITY_PARAMS = {
    "optimal": {
        "query": ("low", "sonnet"),
        "relevance": ("low", "sonnet"),
        "research": ("medium", "sonnet"),
        "extract": ("low", "sonnet"),
        "extract_strategy": ("low", "sonnet"),
        "synthesize": ("medium", "sonnet"),
        "synthesize_strategy": ("high", "sonnet"),
        "select": ("low", "sonnet"),
        "profile": ("medium", "sonnet"),
    },
    "high": {
        "query": ("low", "sonnet"),
        "relevance": ("low", "sonnet"),
        "research": ("high", "opus"),
        "extract": ("low", "sonnet"),
        "extract_strategy": ("medium", "sonnet"),
        "synthesize": ("high", "opus"),
        "synthesize_strategy": ("high", "opus"),
        "select": ("medium", "sonnet"),
        "profile": ("high", "opus"),
    },
}

HYPOTHESIS_DISCLAIMER = {
    "strategy": {
        "en": (
            "> **DISCLAIMER:** This strategy document is a hypothesis reconstructed by an AI analyst "
            "from publicly available sources. It reflects analytical interpretation and may contain "
            "inaccuracies. This is not the company's actual confirmed strategy."
        ),
        "ru": (
            "> **ДИСКЛЕЙМЕР:** Данный документ стратегии является гипотезой, реконструированной "
            "AI-аналитиком на основе публично доступных источников. Документ отражает аналитическую "
            "интерпретацию и может содержать неточности. Это не подтверждённая стратегия компании."
        ),
    },
    "org_structure": {
        "en": (
            "> **DISCLAIMER:** This organizational structure is a hypothesis reconstructed by an AI analyst "
            "from publicly available sources. It may be incomplete or contain inaccuracies."
        ),
        "ru": (
            "> **ДИСКЛЕЙМЕР:** Данная организационная структура является гипотезой, реконструированной "
            "AI-аналитиком на основе публично доступных источников. Структура может быть неполной "
            "или содержать неточности."
        ),
    },
    "profile": {
        "en": (
            "> **DISCLAIMER:** This executive profile is an AI-generated hypothesis based on publicly "
            "available sources. It may contain inaccuracies or outdated information. This is not a "
            "verified biography. Personal data is processed under the user's responsibility; see "
            "PRIVACY.md for details. Delete this file when no longer needed for your analysis."
        ),
        "ru": (
            "> **ДИСКЛЕЙМЕР:** Данный профиль руководителя является гипотезой, сгенерированной ИИ "
            "на основе публично доступных источников. Профиль может содержать неточности или "
            "устаревшую информацию. Это не верифицированная биография. Персональные данные "
            "обрабатываются под ответственность пользователя; см. PRIVACY.md. Удалите этот файл, "
            "когда он больше не нужен для вашего анализа."
        ),
    },
}

DIR_ANALYTICS = "Analytics"
DIR_MATERIALS = "Materials"
DIR_ARTICLES = "Articles"
DIR_ORIGINALS = "Originals"
DIR_PEOPLE = "People"
DIR_IR_RESEARCH = "IR Research"
DIR_PROCESSING = "_processing"

# Directory names that contain generated stage outputs — excluded from collect_materials()
# so that re-running stages doesn't re-ingest previously generated artifacts as source evidence.
# NOTE: Analytics/ is intentionally NOT excluded here. Stage 5 (Facts and Figures) writes to
# Analytics/, and Stage 6 (Strategy) must read that output per the documented corpus rules.
_GENERATED_OUTPUT_DIR_NAMES: frozenset[str] = frozenset({
    DIR_PEOPLE,                   # Stage 4 profile outputs
    DIR_ORIGINALS,                # Raw source pages fetched during Claude WebSearch
})

# Path segments that identify IR Research sidecar pdf/ directories.
# Files inside Materials/IR Research/**/pdf/ are intermediate conversion artifacts;
# the canonical converted data lives in the parallel md/ directory.
_IR_SIDECAR_PDF_SEGMENTS = (DIR_MATERIALS, DIR_IR_RESEARCH)

_RED = "\033[91m"
_RESET = "\033[0m"
_WINDOWS_RESERVED_FILENAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
}

_dns_cache: dict[str, bool] = {}

_STAGE_4_PROFILE_HEADINGS = [
    "### General Information",
    "### Education",
    "### Career Path",
    "### Key Areas of Responsibility",
    "### Strategic Goals and Vision",
    "### Signals from Public Statements (what they value)",
    "### Questions You Can Ask",
    "### Public Materials",
]


def _qp(args: Namespace, task: QualityTask) -> tuple[str, str]:
    effort, default_model = _QUALITY_PARAMS[args.quality][task]
    return effort, args.model or default_model



def lang_suffix(lang: str) -> str:
    if lang == "ru":
        return "\n\nWrite your entire response in Russian."
    return ""


def lang_suffix_preserve_headings(lang: str) -> str:
    """Like lang_suffix but instructs Claude to keep section headings in English.

    Use this for Stage 4 profiles where the validator checks for English headings.
    """
    if lang == "ru":
        return (
            "\n\nWrite all content in Russian. "
            "Keep all section headings exactly as specified above (in English)."
        )
    return ""


def context_block(args: Namespace) -> str:
    if not args.context:
        return ""
    return f"\n\nIMPORTANT — additional context:\n{args.context}"


def sanitize_filename(name: str, max_len: int = 80, fallback: str = "untitled") -> str:
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    name = re.sub(r'[<>:"/\\|?*/]', "", name)
    name = re.sub(r"\.\.+", ".", name)
    name = re.sub(r"\s+", " ", name).strip(". ")
    name = name[:max_len].strip(". ")

    if not name:
        return fallback[:max_len].strip(". ") or "untitled"
    base_name = name.split(".", 1)[0].rstrip(". ").upper()
    if base_name in _WINDOWS_RESERVED_FILENAMES:
        return f"_{name}"[:max_len].strip(". ") or "untitled"
    return name


def extract_json_from_response(text: str):
    match = re.search(r"```(?:json)?\s*\n?([\s\S]*?)```", text)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for start_char in ("[", "{"):
        pos = text.find(start_char)
        if pos == -1:
            continue
        try:
            result, _ = decoder.raw_decode(text, pos)
            return result
        except json.JSONDecodeError:
            pass
    return None


def validate_stage_1_output(search_engine: str, queries: list[str]) -> bool:
    if not queries:
        return False
    if search_engine == "claude":
        return 5 <= len(queries) <= 7
    if search_engine == "ddg":
        return 10 <= len(queries) <= 15
    return False


def validate_stage_4_selection(people: list[dict]) -> bool:
    if not (2 <= len(people) <= 10):
        return False
    for person in people:
        if not isinstance(person, dict):
            return False
        if not isinstance(person.get("name"), str) or not person["name"].strip():
            return False
        if not isinstance(person.get("position"), str) or not person["position"].strip():
            return False
    return True


def validate_stage_4_profile(profile_text: str) -> bool:
    if not profile_text.startswith(_STAGE_4_PROFILE_HEADINGS[0]):
        return False
    heading_positions: list[int] = []
    for heading in _STAGE_4_PROFILE_HEADINGS:
        position = profile_text.find(heading)
        if position == -1:
            return False
        heading_positions.append(position)
    return heading_positions == sorted(heading_positions)


def validate_markdown_artifact(text: str, min_chars: int = 200) -> bool:
    return bool(text and len(text.strip()) >= min_chars)


def normalize_page_range(page_range: str, total_pages: int) -> str | None:
    """Validate and normalize a 1-based PDF page range string."""
    page_range = (page_range or "").strip()
    if not page_range:
        return None

    normalized_parts: list[str] = []
    for raw_part in page_range.split(","):
        part = raw_part.strip()
        if not part:
            return None

        if "-" in part:
            start_text, end_text = (piece.strip() for piece in part.split("-", 1))
            if not start_text.isdigit() or not end_text.isdigit():
                return None
            start = int(start_text)
            end = int(end_text)
            if start < 1 or end < start or end > total_pages:
                return None
            normalized_parts.append(f"{start}-{end}")
            continue

        if not part.isdigit():
            return None
        page = int(part)
        if page < 1 or page > total_pages:
            return None
        normalized_parts.append(str(page))

    return ",".join(normalized_parts) if normalized_parts else None


def validate_citation_artifact(
    text: str,
    *,
    require_evidence: bool = False,
    require_location: bool = True,
    require_footnotes: bool = True,
    allowed_filenames: set[str] | None = None,
) -> tuple[bool, list[str]]:
    """Validate structural citation requirements for generated markdown artifacts."""
    issues: list[str] = []
    allowed_filenames_normalized = None
    if allowed_filenames is not None:
        allowed_filenames_normalized = set()
        for name in allowed_filenames:
            normalized = normalize_citation_filename(name)
            if normalized:
                allowed_filenames_normalized.add(normalized.lower())
            cleaned = str(name).strip().replace("\\", "/").strip("/")
            if cleaned:
                allowed_filenames_normalized.add(cleaned.lower())

    fn_refs = sorted(set(int(n) for n in re.findall(r"\[\^(\d+)\](?!:)", text)))
    fn_defs = {
        int(n): definition.strip()
        for n, definition in re.findall(r"^\[\^(\d+)\]:\s*(.+)$", text, re.MULTILINE)
    }

    if require_footnotes and not fn_refs:
        issues.append("no footnote references found")
        return False, issues

    orphan_refs = [n for n in fn_refs if n not in fn_defs]
    if orphan_refs:
        issues.append(f"orphan footnote references: {orphan_refs}")

    for number in fn_refs:
        definition = fn_defs.get(number, "")
        if not definition:
            continue
        if "источник не указан" in definition.lower() or "source not specified" in definition.lower():
            issues.append(f"footnote [^{number}] has placeholder source text")
        filenames = _CITATION_FILENAME_PATTERN.findall(definition)
        if not filenames:
            issues.append(f"footnote [^{number}] is missing a markdown filename")
        elif allowed_filenames_normalized is not None:
            missing_files = [
                filename for filename in filenames
                if normalize_citation_filename(filename).lower() not in allowed_filenames_normalized
                and filename.strip().replace("\\", "/").strip("/").lower() not in allowed_filenames_normalized
            ]
            if missing_files:
                issues.append(
                    f"footnote [^{number}] cites unknown markdown filename(s): {missing_files}"
                )
        if require_location and not _CITATION_LOCATION_PATTERN.search(definition):
            issues.append(f"footnote [^{number}] is missing page/slide/line location")
        if require_evidence and not _CITATION_EVIDENCE_PATTERN.search(definition):
            issues.append(f"footnote [^{number}] is missing an evidence marker")

    return not issues, issues


def normalize_citation_filename(filename: str) -> str:
    """Normalize citation filenames to the markdown basename."""
    cleaned = str(filename).strip().replace("\\", "/").strip("/")
    if not cleaned:
        return ""
    return Path(cleaned).name


def call_claude(
    prompt: str,
    model: str = "sonnet",
    timeout: int = CLAUDE_TIMEOUT,
    logger: logging.Logger | None = None,
    allowed_tools: list[str] | None = None,
    extra_allowed_dirs: list[Path] | None = None,
    effort: str = "high",
) -> str | None:
    if logger:
        tools_note = f", tools={allowed_tools}" if allowed_tools else ""
        logger.debug(f"Claude call ({len(prompt)} chars, effort={effort}, model={model}{tools_note})...")

    claude_bin = shutil.which("claude")
    if not claude_bin:
        if logger:
            logger.error("claude executable not found in PATH")
        return None

    cmd = [
        claude_bin,
        "-p",
        prompt,
        "--model",
        model,
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    if effort:
        cmd.extend(["--effort", effort])
    if allowed_tools:
        for tool in allowed_tools:
            cmd.extend(["--allowed-tools", tool])
    if extra_allowed_dirs:
        seen_dirs: set[str] = set()
        for directory in extra_allowed_dirs:
            try:
                resolved = str(directory.resolve())
            except OSError:
                continue
            if resolved in seen_dirs:
                continue
            seen_dirs.add(resolved)
            cmd.extend(["--add-dir", resolved])

    for attempt in range(1, 4):
        t0 = time.time()
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                env={
                    **{k: v for k, v in os.environ.items() if k != "CLAUDECODE"},
                    "DISABLE_AUTOUPDATER": "1",
                },
            )
            elapsed = time.time() - t0

            if result.returncode != 0:
                stderr = result.stderr.decode("utf-8", errors="replace").strip()
                stdout = result.stdout.decode("utf-8", errors="replace").strip()
                error_detail = stderr or stdout or "(empty output)"
                _RETRYABLE_PATTERNS = {
                    "timeout", "timed out", "rate limit", "rate_limit",
                    "service unavailable", "overloaded", "529", "503", "502",
                }
                is_retryable = any(p in error_detail.lower() for p in _RETRYABLE_PATTERNS)
                if logger:
                    logger.error(f"Claude returned code {result.returncode} ({elapsed:.1f}s): {error_detail[:500]}")
                if is_retryable and attempt < 3:
                    delay = 30 * attempt
                    if logger:
                        logger.info(f"  Retry {attempt}/3 in {delay}s (retryable error)...")
                    time.sleep(delay)
                    continue
                return None

            # stream-json: extract text from assistant message events
            # (result field is empty in some Claude Code versions due to a known bug)
            raw = result.stdout.decode("utf-8", errors="replace")
            text_parts: list[str] = []
            for line in raw.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "assistant":
                    for block in event.get("message", {}).get("content", []):
                        if isinstance(block, dict) and block.get("type") == "text":
                            text_parts.append(block["text"])
            text = "".join(text_parts)
            if logger:
                logger.debug(f"Claude responded: {len(text)} chars, {elapsed:.1f}s")

            # Retry on suspiciously short responses (e.g. 1-char output from broken sessions).
            if len(text.strip()) < 10 and attempt < 3:
                delay = 15 * attempt
                if logger:
                    logger.warning(f"  Response too short ({len(text)} chars), retry {attempt}/3 in {delay}s...")
                time.sleep(delay)
                continue

            return text

        except subprocess.TimeoutExpired:
            if logger:
                logger.error(f"Claude timeout ({timeout}s)")
            return None
        except Exception as e:
            if logger:
                logger.error(f"Claude error: {e}")
            return None

    if logger:
        logger.debug("Claude call failed after all retries")
    return None


def call_claude_with_files(
    prompt: str,
    file_paths: list[Path],
    model: str = "sonnet",
    timeout: int = CLAUDE_TIMEOUT,
    logger: logging.Logger | None = None,
    allowed_tools: list[str] | None = None,
    effort: str = "high",
) -> str | None:
    # Build a file listing with names and sizes for citation traceability
    file_lines: list[str] = []
    for p in file_paths:
        size_kb = p.stat().st_size // 1024 if p.exists() else 0
        file_lines.append(f"- `{p.name}` ({size_kb} KB) — {p}")
    files_section = "\n".join(file_lines)
    full_prompt = (
        f"{prompt}\n\n"
        f"## Source files (use these exact filenames in citations):\n{files_section}\n\n"
        f"Read the following files:\n" + "\n".join(str(p) for p in file_paths)
    )
    return call_claude(
        full_prompt,
        model,
        timeout,
        logger,
        allowed_tools=allowed_tools,
        extra_allowed_dirs=[p.parent for p in file_paths],
        effort=effort,
    )


def _build_search_mode_instruction(search_engine: str) -> str:
    if search_engine == "claude":
        return (
            "You are in Claude WebSearch mode. Return exactly 5-7 broad research themes as a JSON array of strings. "
            "Do not return DDG-style keyword queries."
        )
    return (
        "You are in DuckDuckGo mode. Return exactly 10-15 concrete search-engine queries as a JSON array of strings. "
        "Do not return broad research themes."
    )


def _detect_pdf_converter() -> Path | None:
    local = Path(__file__).parent / "pdf_to_md_claude.py"
    if local.exists():
        return local
    found = shutil.which("pdf_to_md_claude.py") or shutil.which("pdf_to_md_claude")
    if found:
        return Path(found)
    return None


def load_prompt(stage_name: str, prompts_dir: Path) -> str:
    prompt_file = prompts_dir / f"{stage_name}.md"
    if not prompt_file.exists():
        raise FileNotFoundError(f"Prompt template not found: {prompt_file}")
    return prompt_file.read_text(encoding="utf-8")


def browser_headers(
    url: str,
    *,
    accept_pdf: bool = False,
    user_agent: str | None = None,
) -> dict[str, str]:
    parsed = urlparse(url)
    headers = {
        "User-Agent": user_agent or _BROWSER_USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
    }
    if accept_pdf:
        headers["Accept"] = "application/pdf,application/octet-stream;q=0.9,*/*;q=0.8"
    else:
        headers["Accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    if parsed.scheme and parsed.netloc:
        headers["Referer"] = f"{parsed.scheme}://{parsed.netloc}/"
    return headers


def is_too_many_redirects_error(exc: Exception) -> bool:
    return exc.__class__.__name__ == "TooManyRedirects"


def _is_ir_sidecar_pdf_path(rel_parts: tuple[str, ...]) -> bool:
    """Check if path is inside Materials/IR Research/**/pdf/ (sidecar artifacts)."""
    try:
        mat_idx = rel_parts.index(_IR_SIDECAR_PDF_SEGMENTS[0])
        ir_idx = rel_parts.index(_IR_SIDECAR_PDF_SEGMENTS[1])
        if ir_idx == mat_idx + 1 and "pdf" in rel_parts[ir_idx + 1:]:
            return True
    except ValueError:
        pass
    return False


def collect_materials(workdir: Path, extensions: set[str] | None = None) -> list[Path]:
    if extensions is None:
        extensions = {".md"}
    result = []
    for p in workdir.rglob("*"):
        try:
            rel_parts = p.relative_to(workdir).parts
        except ValueError:
            rel_parts = p.parts
        if any(
            part in (DIR_PROCESSING, "__pycache__", "prompts")
            or part in _GENERATED_OUTPUT_DIR_NAMES
            or part.startswith(".")
            for part in rel_parts
        ):
            continue
        if _is_ir_sidecar_pdf_path(rel_parts):
            continue
        if p.is_file() and p.name in PROJECT_METADATA_FILENAMES:
            continue
        if p.is_file() and p.suffix.lower() in extensions:
            result.append(p)
    return sorted(result)


def estimate_text_size(file_paths: list[Path]) -> int:
    total = 0
    for p in file_paths:
        if p.suffix.lower() == ".md":
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def file_summaries(file_paths: list[Path], max_chars: int = 500) -> str:
    lines: list[str] = []
    for p in file_paths:
        try:
            if p.suffix.lower() == ".md":
                content = p.read_text(encoding="utf-8", errors="replace")[:max_chars]
                preview = content.replace("\n", " ").strip()
            else:
                preview = f"[{p.suffix} file]"
        except OSError:
            preview = "[could not read]"
        lines.append(f"- {p.name}: {preview}")
    return "\n".join(lines)


def chunk_file_list(file_paths: list[Path], max_chars: int = CHUNK_SIZE) -> list[list[Path]]:
    chunks: list[list[Path]] = []
    current: list[Path] = []
    current_size = 0
    for p in file_paths:
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if current and current_size + size > max_chars:
            chunks.append(current)
            current = []
            current_size = 0
        current.append(p)
        current_size += size
    if current:
        chunks.append(current)
    return chunks


def _find_clean_cutoff(text: str, max_chars: int) -> int:
    """Find a clean cutoff position at a sentence/paragraph boundary within *text*.

    Looks for paragraph breaks, sentence ends, and line breaks in a 2 000-char
    window before *max_chars*.  Returns *max_chars* unchanged when no good
    boundary is found in the first half of the text.
    """
    cutoff = max_chars
    window_start = max(max_chars - 2_000, 0)
    snippet = text[window_start:max_chars]
    candidate_offsets = [
        snippet.rfind("\n\n"),
        snippet.rfind(". "),
        snippet.rfind("! "),
        snippet.rfind("? "),
        snippet.rfind("\n"),
    ]
    best_offset = max(candidate_offsets)
    if best_offset >= 0:
        two_char_breaks = {". ", "! ", "? ", "\n\n"}
        offset_len = 2 if snippet[best_offset : best_offset + 2] in two_char_breaks else 1
        candidate_cutoff = window_start + best_offset + offset_len
        if candidate_cutoff >= max_chars // 2:
            cutoff = candidate_cutoff
    return cutoff


def chunk_text_blocks(text_blocks: list[str], max_chars: int = CHUNK_SIZE) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_size = 0
    separator = "\n\n---\n\n"
    separator_size = len(separator)

    for block in text_blocks:
        if not block:
            continue
        block = block.strip()
        if not block:
            continue

        block_size = len(block)
        if current and current_size + separator_size + block_size > max_chars:
            chunks.append(separator.join(current))
            current = []
            current_size = 0

        if block_size > max_chars:
            if current:
                chunks.append(separator.join(current))
                current = []
                current_size = 0
            cutoff = _find_clean_cutoff(block, max_chars)
            chunks.append(block[:cutoff].rstrip())
            continue

        if current:
            current_size += separator_size
        current.append(block)
        current_size += block_size

    if current:
        chunks.append(separator.join(current))
    return chunks


def truncate_text_for_prompt(
    text: str,
    max_chars: int = ARTICLE_PROMPT_TEXT_LIMIT,
    truncation_note: str = "\n\n[...text truncated...]",
) -> str:
    if len(text) <= max_chars:
        return text

    cutoff = _find_clean_cutoff(text, max_chars)
    return text[:cutoff].rstrip() + truncation_note


def _has_converted_markdown(path: Path) -> bool:
    direct_md = path.with_suffix(".md")
    if direct_md.exists():
        return True
    if path.parent.name.lower() == "pdf":
        parallel_md = path.parent.parent / "md" / direct_md.name
        if parallel_md.exists():
            return True
    return False


def find_convertible_files(workdir: Path, *, exclude_dirs: list[Path] | None = None) -> list[Path]:
    result: list[Path] = []
    _resolved_excludes = [d.resolve() for d in exclude_dirs] if exclude_dirs else []
    for p in workdir.rglob("*"):
        try:
            rel_parts = p.relative_to(workdir).parts
        except ValueError:
            rel_parts = p.parts
        if any(part in (DIR_PROCESSING, "__pycache__", "prompts") or part.startswith(".") for part in rel_parts):
            continue
        if _resolved_excludes and any(p.resolve().is_relative_to(d) for d in _resolved_excludes):
            continue
        if p.is_file() and p.suffix.lower() in {".pdf", ".docx"} and not _has_converted_markdown(p):
            result.append(p)
    return sorted(result)


def convert_pdf(
    pdf_path: Path,
    logger: logging.Logger,
    model: str = "sonnet",
    pdf_converter: Path | None = None,
) -> Path | None:
    if pdf_converter is None:
        logger.warning(f"  Skipping PDF conversion (pdf_to_md_claude.py not found): {pdf_path.name}")
        logger.warning("  Use --pdf-converter /path/to/pdf_to_md_claude.py to enable PDF conversion")
        return None

    md_path = pdf_path.with_suffix(".md")
    logger.info(f"  PDF -> MD: {pdf_path.name}")
    cmd = [
        sys.executable,
        str(pdf_converter),
        str(pdf_path),
        "-o",
        str(md_path),
        "--clean",
        "--model",
        model,
    ]
    t0 = time.time()
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=PDF_CONVERSION_TIMEOUT,
            env={
                **{k: v for k, v in os.environ.items() if k != "CLAUDECODE"},
                "DISABLE_AUTOUPDATER": "1",
            },
        )
        elapsed = time.time() - t0
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            logger.error(f"  Conversion error for {pdf_path.name} ({elapsed:.1f}s): {stderr[:500]}")
            return None
        if not md_path.exists():
            logger.error(f"  Output file not created: {md_path.name}")
            return None
        logger.info(f"  Done: {md_path.name} ({md_path.stat().st_size // 1024} KB, {elapsed:.1f}s)")
        return md_path
    except subprocess.TimeoutExpired:
        logger.error(f"  PDF conversion timeout ({PDF_CONVERSION_TIMEOUT}s): {pdf_path.name}")
        return None
    except Exception as e:
        logger.error(f"  PDF conversion error {pdf_path.name}: {e}")
        return None


def convert_docx(docx_path: Path, logger: logging.Logger) -> Path | None:
    if pypandoc is None:
        logger.error("  pypandoc not installed: pip install pypandoc")
        return None

    md_path = docx_path.with_suffix(".md")
    logger.info(f"  DOCX -> MD: {docx_path.name}")
    t0 = time.time()
    try:
        pypandoc.convert_file(str(docx_path), "md", outputfile=str(md_path))
        elapsed = time.time() - t0
        if not md_path.exists():
            logger.error(f"  Output file not created: {md_path.name}")
            return None
        logger.info(f"  Done: {md_path.name} ({md_path.stat().st_size // 1024} KB, {elapsed:.1f}s)")
        return md_path
    except Exception as e:
        logger.error(f"  DOCX conversion error {docx_path.name}: {e}")
        return None


def convert_documents(args: Namespace, logger: logging.Logger) -> list[Path]:
    exclude_dirs: list[Path] = []
    research_dir = getattr(args, "research_dir", None)
    if research_dir and Path(research_dir).resolve().is_relative_to(args.workdir.resolve()):
        exclude_dirs.append(Path(research_dir))
    files = find_convertible_files(args.workdir, exclude_dirs=exclude_dirs)
    if not files:
        logger.info("Stage 0: no new PDF/DOCX files to convert")
        return []

    logger.info("=" * 60)
    logger.info(f"Stage 0/pre-stage: document conversion ({len(files)} files)")
    logger.info("=" * 60)

    converted: list[Path] = []
    conversion_model = args.model or "sonnet"
    for file_path in files:
        if file_path.suffix.lower() == ".pdf":
            result = convert_pdf(file_path, logger, conversion_model, args.pdf_converter)
        else:
            result = convert_docx(file_path, logger)
        if result:
            converted.append(result)

    logger.info(f"Converted: {len(converted)}/{len(files)} files")
    return converted


# ── Sources manifest ─────────────────────────────────────────────────────────

SOURCES_FILENAME = "sources.json"


def _load_sources(workdir: Path) -> dict:
    path = workdir / SOURCES_FILENAME
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {"files": []}
    return {"files": []}


def _save_sources(workdir: Path, data: dict) -> None:
    path = workdir / SOURCES_FILENAME
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def unique_output_path(path: Path) -> Path:
    """Return a non-colliding path by appending -N before the suffix if needed."""
    if not path.exists():
        return path

    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def remap_source_local_paths(workdir: Path, path_map: dict[Path, Path]) -> None:
    """Rewrite sources.json local_path entries after copying files into the workdir."""
    if not path_map:
        return

    data = _load_sources(workdir)
    if not data.get("files"):
        return

    string_map: dict[str, Path] = {}
    for src, dst in path_map.items():
        string_map[str(src.resolve())] = dst
        if src.is_relative_to(workdir):
            string_map[str(src.relative_to(workdir))] = dst
    changed = False
    for entry in data["files"]:
        local_path = entry.get("local_path")
        if not isinstance(local_path, str):
            continue
        dst = string_map.get(local_path)
        if not dst:
            continue
        entry["local_path"] = (
            str(dst.relative_to(workdir))
            if dst.is_relative_to(workdir)
            else str(dst)
        )
        entry["filename"] = dst.name
        changed = True

    if changed:
        _save_sources(workdir, data)


# Document type weights for confidence scoring
DOCUMENT_TYPE_WEIGHTS: dict[str, float] = {
    "annual_report": 1.0,
    "strategic_doc": 1.0,
    "presentation": 0.95,
    "press_release": 0.85,
    "earnings_call": 0.85,
    "official_website": 0.7,
    "interview": 0.7,
    "article": 0.5,
    "secondary": 0.2,
    "unknown": 0.3,
}

OFFICIAL_DOMAINS: frozenset[str] = frozenset()  # populated per-run via record_source


def _extract_domain(url: str) -> str:
    """Extract domain from URL."""
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def _guess_published_year(url: str, title: str, description: str) -> int | None:
    """Try to extract a publication year from URL, title, or description."""
    import re
    for text in (url, title, description):
        m = re.search(r"20[12]\d", text)
        if m:
            year = int(m.group())
            if 2015 <= year <= 2030:
                return year
    return None


def record_source(
    workdir: Path,
    *,
    url: str,
    local_path: Path,
    source_type: str = "pdf",
    title: str = "",
    description: str = "",
    document_type: str = "",
    is_official: bool | None = None,
    source_tier: int | None = None,
    published_year: int | None = None,
) -> None:
    """Record a URL→file mapping in sources.json with rich metadata.

    ``source_tier`` (1-4):
        1 = Official strategy (IR presentations, annual reports, strategy updates)
        2 = Official communications (press releases, company news, earnings calls)
        3 = Authoritative external (rating agencies, analysts, CEO interviews in media)
        4 = Secondary (blogs, forums, aggregators, opinion pieces)
    """
    data = _load_sources(workdir)
    domain = _extract_domain(url)
    if published_year is None:
        published_year = _guess_published_year(url, title, description)

    # Auto-detect is_official from domain if not explicitly set
    if is_official is None:
        official_domains = _get_official_domains(data)
        if document_type in ("annual_report", "strategic_doc", "presentation", "press_release"):
            is_official = True
        elif domain and domain in official_domains:
            is_official = True
        else:
            is_official = False

    # Auto-assign tier from document_type if not provided
    if source_tier is None:
        if document_type in ("annual_report", "strategic_doc", "presentation"):
            source_tier = 1
        elif document_type == "press_release":
            source_tier = 2
        elif is_official:
            source_tier = 2
        else:
            source_tier = 4  # unknown → assume secondary

    entry_data = {
        "url": url,
        "local_path": str(local_path.relative_to(workdir)) if local_path.is_relative_to(workdir) else str(local_path),
        "filename": local_path.name,
        "type": source_type,
        "document_type": document_type or source_type,
        "source_tier": source_tier,
        "is_official": is_official,
        "domain": domain,
        "published_year": published_year,
        "title": title,
        "description": description,
        "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }

    # Deduplicate by (local_path, url) — one file can have multiple source URLs
    rel_path = entry_data["local_path"]
    for i, existing in enumerate(data["files"]):
        if existing.get("local_path") == rel_path and existing.get("url") == url:
            data["files"][i] = entry_data
            _save_sources(workdir, data)
            return
    data["files"].append(entry_data)
    _save_sources(workdir, data)


# ── Confidence scorer ────────────────────────────────────────────────────────

# Playing to Win section aliases → canonical names
_PTW_SECTIONS: dict[str, str] = {
    # English
    "winning aspiration": "winning_aspiration",
    "where to play": "where_to_play",
    "how to win": "how_to_win",
    "capabilities": "capabilities",
    "management systems": "management_systems",
    "strategic priorities": "strategic_priorities",
    "market context": "market_context",
    "key risks": "risks",
    "risks and challenges": "risks",
    "risks": "risks",
    # Russian
    "амбиция победы": "winning_aspiration",
    "стремление к победе": "winning_aspiration",
    "winning aspiration": "winning_aspiration",
    "где играть": "where_to_play",
    "где играем": "where_to_play",
    "поле игры": "where_to_play",
    "как побеждать": "how_to_win",
    "как победить": "how_to_win",
    "как выиграть": "how_to_win",
    "способности": "capabilities",
    "компетенции": "capabilities",
    "ключевые компетенции": "capabilities",
    "системы управления": "management_systems",
    "управленческие системы": "management_systems",
    "стратегические приоритеты": "strategic_priorities",
    "приоритеты по направлениям": "strategic_priorities",
    "рыночный контекст": "market_context",
    "рынок и тренды": "market_context",
    "макросреда": "market_context",
    "ключевые риски": "risks",
    "риски и вызовы": "risks",
    "риски": "risks",
}

# Weights for the 5-signal formula
_W_SOURCE_QUALITY = 0.35
_W_DIRECTNESS = 0.25
_W_CORROBORATION = 0.20
_W_RECENCY = 0.10
_W_CITATION_QUALITY = 0.10

# Boost for strategic documents
_STRATEGIC_DOC_BOOST = 15
_ANNUAL_REPORT_STRATEGY_BOOST = 10


def parse_strategy_citations(strategy_text: str) -> dict:
    """Parse a strategy markdown into sections with their footnote references.

    Returns::

        {
            "sections": {
                "winning_aspiration": {"footnotes": [1, 3, 5], "text_length": 1234},
                ...
            },
            "footnotes": {
                1: {"definition": "...", "files": ["file.md"], "evidence": "declared", "has_location": True},
                ...
            },
        }
    """
    lines = strategy_text.split("\n")

    # --- Pass 1: identify sections and their footnote references ---
    sections: dict[str, dict] = {}
    current_section = "preamble"
    section_texts: dict[str, list[str]] = {"preamble": []}

    for line in lines:
        # Detect section headings (## 1. WINNING ASPIRATION, etc.)
        stripped = line.strip().lower()
        for alias, canonical in _PTW_SECTIONS.items():
            if alias in stripped and line.strip().startswith("#"):
                current_section = canonical
                if canonical not in section_texts:
                    section_texts[canonical] = []
                break
        section_texts.setdefault(current_section, []).append(line)

    # Extract footnote references per section
    fn_pattern = re.compile(r"\[\^(\d+)\](?!:)")
    for section_name, text_lines in section_texts.items():
        if section_name == "preamble":
            continue
        full_text = "\n".join(text_lines)
        refs = sorted(set(int(m.group(1)) for m in fn_pattern.finditer(full_text)))
        sections[section_name] = {
            "footnotes": refs,
            "text_length": len(full_text),
        }

    # --- Pass 2: parse footnote definitions ---
    fn_def_pattern = re.compile(
        r"^\[\^(\d+)\]:\s*(.+)$", re.MULTILINE
    )
    footnotes: dict[int, dict] = {}
    for m in fn_def_pattern.finditer(strategy_text):
        fn_num = int(m.group(1))
        definition = m.group(2).strip()

        files = [normalize_citation_filename(f) for f in _CITATION_FILENAME_PATTERN.findall(definition)]
        evidence_markers = _CITATION_EVIDENCE_PATTERN.findall(definition)
        has_location = bool(_CITATION_LOCATION_PATTERN.search(definition))

        # Determine evidence level: take the strongest marker
        evidence = "unknown"
        if evidence_markers:
            markers_lower = [em.lower() for em in evidence_markers]
            if "declared" in markers_lower:
                evidence = "declared"
            elif "supported" in markers_lower:
                evidence = "supported"
            elif "inferred" in markers_lower:
                evidence = "inferred"

        footnotes[fn_num] = {
            "definition": definition,
            "files": files,
            "evidence": evidence,
            "has_location": has_location,
        }

    return {"sections": sections, "footnotes": footnotes}


def _get_official_domains(sources_data: dict) -> set[str]:
    """Extract domains that are known to be official company domains."""
    domains: set[str] = set()
    for entry in sources_data.get("files", []):
        if entry.get("is_official") and entry.get("domain"):
            domains.add(entry["domain"])
    return domains


def _upgrade_document_type(doc_type: str, domain: str, official_domains: set[str]) -> str:
    """Upgrade article to official_website if domain matches a known official domain."""
    if doc_type in ("article", "unknown") and domain in official_domains:
        return "official_website"
    return doc_type


def score_confidence(
    parsed: dict,
    sources_data: dict,
    current_year: int | None = None,
) -> dict:
    """Compute evidence-based confidence scores per section.

    Returns::

        {
            "overall": 76,
            "label": "medium-high",
            "sections": {
                "winning_aspiration": {"score": 82, "label": "high", "footnote_count": 5, ...},
                ...
            },
            "positive_drivers": [...],
            "negative_drivers": [...],
            "weakly_supported": [...],
        }
    """
    if current_year is None:
        current_year = int(time.strftime("%Y"))

    # Build filename → source metadata lookup
    source_lookup: dict[str, dict] = {}
    for entry in sources_data.get("files", []):
        fname = entry.get("filename", "")
        # Also index by md counterpart (pdf→md)
        md_name = Path(fname).with_suffix(".md").name if fname else ""
        for key in (fname, md_name):
            if key:
                source_lookup[key.lower()] = entry

    footnotes = parsed["footnotes"]
    sections = parsed["sections"]

    section_scores: dict[str, dict] = {}
    all_weakly_supported: list[str] = []
    positive_drivers: list[str] = []
    negative_drivers: list[str] = []

    for section_name, section_data in sections.items():
        fn_nums = section_data["footnotes"]
        if not fn_nums:
            section_scores[section_name] = {
                "score": 0,
                "label": "no citations",
                "footnote_count": 0,
                "unique_sources": 0,
                "has_strategic_doc": False,
                "detail": "No footnotes found in this section",
            }
            negative_drivers.append(f"{section_name}: no citations at all")
            continue

        # Collect signals across all footnotes in this section
        source_quality_scores: list[float] = []
        directness_scores: list[float] = []
        citation_quality_scores: list[float] = []
        unique_files: set[str] = set()
        unique_domains: set[str] = set()
        years: list[int] = []
        has_strategic_doc = False

        for fn_num in fn_nums:
            fn = footnotes.get(fn_num)
            if not fn:
                citation_quality_scores.append(0.0)
                continue

            # Citation quality: has location reference?
            citation_quality_scores.append(1.0 if fn["has_location"] else 0.3)

            # Directness from evidence marker
            ev = fn["evidence"]
            if ev == "declared":
                directness_scores.append(1.0)
            elif ev == "supported":
                directness_scores.append(0.6)
            elif ev == "inferred":
                directness_scores.append(0.2)
            else:
                directness_scores.append(0.4)  # unknown → assume moderate

            # Source quality from each file in the footnote
            for fname in fn["files"]:
                unique_files.add(fname.lower())
                meta = source_lookup.get(fname.lower(), {})
                tier = meta.get("source_tier")
                doc_type = meta.get("document_type", "unknown")
                domain = meta.get("domain", "")
                year = meta.get("published_year")

                # Use tier directly if available, fallback to document_type weight
                if tier in (1, 2, 3, 4):
                    tier_weights = {1: 1.0, 2: 0.85, 3: 0.7, 4: 0.3}
                    weight = tier_weights[tier]
                else:
                    weight = DOCUMENT_TYPE_WEIGHTS.get(doc_type, 0.3)
                source_quality_scores.append(weight)

                if domain:
                    unique_domains.add(domain)
                else:
                    # No domain in source_lookup — use filename stem as a proxy
                    # so files from different sources count for corroboration
                    unique_domains.add(f"_file_{fname.lower()}")
                if year:
                    years.append(year)

                if tier == 1 or doc_type in ("strategic_doc", "presentation", "annual_report"):
                    has_strategic_doc = True

            if not fn["files"]:
                # Footnote with no parseable filename
                source_quality_scores.append(0.2)

        # Compute averages
        avg_source = sum(source_quality_scores) / len(source_quality_scores) if source_quality_scores else 0
        avg_direct = sum(directness_scores) / len(directness_scores) if directness_scores else 0
        avg_cite_q = sum(citation_quality_scores) / len(citation_quality_scores) if citation_quality_scores else 0

        # Corroboration: unique domains (not just files — articles from same domain ≈ same source)
        corroboration = min(1.0, (len(unique_domains) - 1) / 2) if unique_domains else 0.0

        # Recency: average year distance
        if years:
            avg_year = sum(years) / len(years)
            recency = max(0.0, min(1.0, 1.0 - (current_year - avg_year) / 5))
        else:
            recency = 0.5  # unknown

        # Weighted score (0–1)
        raw = (
            _W_SOURCE_QUALITY * avg_source
            + _W_DIRECTNESS * avg_direct
            + _W_CORROBORATION * corroboration
            + _W_RECENCY * recency
            + _W_CITATION_QUALITY * avg_cite_q
        )

        # Scale to 0–100
        score = int(raw * 100)

        # Strategic doc boost
        if has_strategic_doc:
            score = min(100, score + _STRATEGIC_DOC_BOOST)

        # Label
        if score >= 80:
            label = "high"
        elif score >= 60:
            label = "medium-high"
        elif score >= 40:
            label = "medium"
        elif score >= 20:
            label = "low"
        else:
            label = "very low"

        section_scores[section_name] = {
            "score": score,
            "label": label,
            "footnote_count": len(fn_nums),
            "unique_sources": len(unique_files),
            "unique_domains": len(unique_domains),
            "has_strategic_doc": has_strategic_doc,
            "avg_directness": round(avg_direct, 2),
        }

        # Drivers
        if has_strategic_doc and avg_direct > 0.7:
            positive_drivers.append(
                f"{section_name}: backed by strategic documents with direct declarations (score {score})"
            )
        if score < 50:
            negative_drivers.append(
                f"{section_name}: weak evidence (score {score}, {len(unique_files)} sources, directness {avg_direct:.1f})"
            )
            all_weakly_supported.append(section_name)

    # Overall score: weighted average by text length
    total_text = sum(s["text_length"] for s in sections.values())
    if total_text > 0 and section_scores:
        overall = sum(
            section_scores[name]["score"] * sections[name]["text_length"]
            for name in section_scores
            if name in sections
        ) / total_text
    else:
        overall = 0

    overall = int(overall)
    if overall >= 80:
        overall_label = "high"
    elif overall >= 60:
        overall_label = "medium-high"
    elif overall >= 40:
        overall_label = "medium"
    elif overall >= 20:
        overall_label = "low"
    else:
        overall_label = "very low"

    return {
        "overall": overall,
        "label": overall_label,
        "sections": section_scores,
        "positive_drivers": positive_drivers,
        "negative_drivers": negative_drivers,
        "weakly_supported": all_weakly_supported,
    }


def format_confidence_report(scores: dict, company: str, language: str = "en") -> str:
    """Format confidence scores into a markdown report."""
    s = scores
    lines: list[str] = []

    lines.append(f"# Strategy Confidence: {company}\n")
    lines.append(f"**Overall confidence: {s['overall']}/100 ({s['label']})**\n")

    # Section table
    lines.append("## Confidence by Section\n")
    lines.append("| Section | Score | Label | Citations | Sources | Domains | Strategic Doc | Directness |")
    lines.append("|---------|-------|-------|-----------|---------|---------|---------------|------------|")
    for name, data in sorted(s["sections"].items(), key=lambda x: -x[1]["score"]):
        display_name = name.replace("_", " ").title()
        strat = "yes" if data.get("has_strategic_doc") else "no"
        lines.append(
            f"| {display_name} | **{data['score']}** | {data['label']} "
            f"| {data['footnote_count']} | {data['unique_sources']} "
            f"| {data.get('unique_domains', 0)} | {strat} "
            f"| {data.get('avg_directness', 0):.0%} |"
        )

    # Positive drivers
    if s["positive_drivers"]:
        lines.append("\n## Positive Drivers\n")
        for d in s["positive_drivers"]:
            lines.append(f"- {d}")

    # Negative drivers
    if s["negative_drivers"]:
        lines.append("\n## Negative Drivers\n")
        for d in s["negative_drivers"]:
            lines.append(f"- {d}")

    # Weakly supported
    if s["weakly_supported"]:
        lines.append("\n## Weakly Supported Sections\n")
        for name in s["weakly_supported"]:
            lines.append(f"- **{name.replace('_', ' ').title()}** — needs stronger evidence")

    # Methodology
    lines.append("\n## Methodology\n")
    lines.append("Score = 0.35×source_quality + 0.25×directness + 0.20×corroboration + 0.10×recency + 0.10×citation_quality")
    lines.append("")
    lines.append("- **Source quality**: Tier 1 (official strategy)=1.0, Tier 2 (official comms)=0.85, Tier 3 (authoritative external)=0.7, Tier 4 (secondary)=0.3")
    lines.append("- **Directness**: DECLARED=1.0, SUPPORTED=0.6, INFERRED=0.2")
    lines.append("- **Corroboration**: unique domains citing the thesis (deduplicated)")
    lines.append("- **Recency**: years from current year (5-year decay)")
    lines.append("- **Citation quality**: has page/line reference=1.0, no location=0.3")
    lines.append("- **Strategic doc boost**: +15 if section backed by strategic_doc/presentation")

    return "\n".join(lines) + "\n"


def download_pdf(url: str, dest: Path, logger: logging.Logger) -> Path | None:
    """Download a PDF file from *url* to *dest*. Returns dest on success."""
    if requests is None:
        logger.error("  requests not installed: pip install requests")
        return None
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        logger.warning(f"  Invalid URL scheme: {url[:80]}")
        return None
    if _is_private_url(url):
        logger.warning(f"  Blocked private URL: {url[:80]}")
        return None

    headers = browser_headers(url, accept_pdf=True)
    try:
        with requests.get(url, timeout=60, headers=headers, stream=True) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")
            if not any(t in content_type.lower() for t in ["pdf", "octet-stream"]):
                logger.warning(f"  Not a PDF ({content_type}): {url[:80]}")
                return None
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    f.write(chunk)
        size_mb = dest.stat().st_size / (1024 * 1024)
        logger.info(f"  Downloaded: {dest.name} ({size_mb:.1f} MB)")
        return dest
    except Exception as e:
        if is_too_many_redirects_error(e):
            logger.error(f"  Download failed {url[:80]}: redirect loop while resolving URL")
        else:
            logger.error(f"  Download failed {url[:80]}: {e}")
        if dest.exists():
            dest.unlink()
        return None


def _is_md_content_valid(path: Path, min_chars: int = 100) -> bool:
    """Check that an MD file has real content beyond HTML comments."""
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return False
    import re
    without_comments = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL).strip()
    return len(without_comments) >= min_chars


def convert_pdf_pages(
    pdf_path: Path,
    md_path: Path,
    page_range: str,
    logger: logging.Logger,
    model: str = "sonnet",
    pdf_converter: Path | None = None,
) -> Path | None:
    """Convert specific pages of a PDF to Markdown via pdf_to_md_claude.py.

    Retries up to *PDF_CONVERSION_MAX_RETRIES* times on failure.
    Deletes broken output files so they are not mistaken for valid cache.
    """
    if pdf_converter is None:
        logger.warning(f"  Skipping PDF conversion (pdf_to_md_claude.py not found): {pdf_path.name}")
        return None

    md_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        str(pdf_converter),
        str(pdf_path),
        "-o",
        str(md_path),
        "--clean",
        "--model",
        model,
        "--pages",
        page_range,
    ]

    for attempt in range(1, PDF_CONVERSION_MAX_RETRIES + 1):
        prefix = f"  PDF -> MD: {pdf_path.name} (pages {page_range})"
        if attempt > 1:
            prefix = f"  PDF -> MD [attempt {attempt}/{PDF_CONVERSION_MAX_RETRIES}]: {pdf_path.name} (pages {page_range})"
        logger.info(prefix)

        t0 = time.time()
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=PDF_CONVERSION_TIMEOUT,
                env={
                    **{k: v for k, v in os.environ.items() if k != "CLAUDECODE"},
                    "DISABLE_AUTOUPDATER": "1",
                },
            )
            elapsed = time.time() - t0

            if result.returncode != 0:
                stderr = result.stderr.decode("utf-8", errors="replace").strip()
                logger.error(f"  Conversion error for {pdf_path.name} ({elapsed:.1f}s): {stderr[:500]}")
                # Clean up broken output
                if md_path.exists():
                    md_path.unlink()
                if attempt < PDF_CONVERSION_MAX_RETRIES:
                    logger.info(f"  Retrying in {PDF_CONVERSION_RETRY_DELAY}s...")
                    time.sleep(PDF_CONVERSION_RETRY_DELAY)
                    continue
                return None

            if not md_path.exists():
                logger.error(f"  Output file not created: {md_path.name}")
                if attempt < PDF_CONVERSION_MAX_RETRIES:
                    logger.info(f"  Retrying in {PDF_CONVERSION_RETRY_DELAY}s...")
                    time.sleep(PDF_CONVERSION_RETRY_DELAY)
                    continue
                return None

            if not _is_md_content_valid(md_path):
                size = md_path.stat().st_size
                logger.warning(f"  Output file has no real content ({size} bytes): {md_path.name}")
                md_path.unlink()
                if attempt < PDF_CONVERSION_MAX_RETRIES:
                    logger.info(f"  Retrying in {PDF_CONVERSION_RETRY_DELAY}s...")
                    time.sleep(PDF_CONVERSION_RETRY_DELAY)
                    continue
                return None

            logger.info(f"  Done: {md_path.name} ({md_path.stat().st_size // 1024} KB, {elapsed:.1f}s)")
            return md_path

        except subprocess.TimeoutExpired:
            logger.error(f"  PDF conversion timeout ({PDF_CONVERSION_TIMEOUT}s): {pdf_path.name}")
            if md_path.exists():
                md_path.unlink()
            if attempt < PDF_CONVERSION_MAX_RETRIES:
                logger.info(f"  Retrying in {PDF_CONVERSION_RETRY_DELAY}s...")
                time.sleep(PDF_CONVERSION_RETRY_DELAY)
                continue
            return None
        except Exception as e:
            logger.error(f"  PDF conversion error {pdf_path.name}: {e}")
            if md_path.exists():
                md_path.unlink()
            if attempt < PDF_CONVERSION_MAX_RETRIES:
                logger.info(f"  Retrying in {PDF_CONVERSION_RETRY_DELAY}s...")
                time.sleep(PDF_CONVERSION_RETRY_DELAY)
                continue
            return None

    return None


def _is_private_url(url: str) -> bool:
    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        return True
    try:
        addr = ipaddress.ip_address(hostname)
        return addr.is_private or addr.is_loopback or addr.is_reserved or addr.is_link_local
    except ValueError:
        pass
    if hostname in _dns_cache:
        return _dns_cache[hostname]
    try:
        for info in socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM):
            addr = ipaddress.ip_address(info[4][0])
            if addr.is_private or addr.is_loopback or addr.is_reserved or addr.is_link_local:
                _dns_cache[hostname] = True
                return True
    except (socket.gaierror, OSError):
        _dns_cache[hostname] = True
        return True
    _dns_cache[hostname] = False
    return False


def fetch_url_text(
    url: str,
    *,
    max_bytes: int = HTTP_MAX_BYTES,
    timeout: int = 20,
    user_agent: str | None = None,
) -> str | None:
    if requests is None or trafilatura is None:
        return None
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        return None  # reject file://, ftp://, gopher://, and other non-HTTP schemes
    if not parsed.netloc:
        return None
    if _is_private_url(url):
        return None

    headers = browser_headers(url, user_agent=user_agent)
    with requests.get(url, timeout=timeout, headers=headers, stream=True) as resp:
        resp.raise_for_status()
        content_type = resp.headers.get("Content-Type", "")
        if "pdf" in content_type.lower():
            return None
        content_length = resp.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    return None
            except ValueError:
                pass

        chunks: list[bytes] = []
        total = 0
        for chunk in resp.iter_content(chunk_size=16384, decode_unicode=False):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                return None
            chunks.append(chunk)

        encoding = resp.encoding or "utf-8"
    html = b"".join(chunks).decode(encoding, errors="replace")
    text = trafilatura.extract(html, include_comments=False, include_tables=True)
    if not text or len(text) < 200:
        return None
    return text


def save_original_pages(article_text: str, originals_dir: Path, article_index: int, logger: logging.Logger) -> None:
    if requests is None or trafilatura is None:
        return

    urls = re.findall(r'https?://[^\s\)\]\"\']+', article_text)
    seen: set[str] = set()
    saved = 0
    for url in urls:
        url = url.rstrip(".,;")
        if url in seen:
            continue
        seen.add(url)
        try:
            text = fetch_url_text(url, max_bytes=HTTP_MAX_BYTES, timeout=20)
            if not text:
                continue
            saved += 1
            safe_url = sanitize_filename(url, max_len=80)
            filename = f"{article_index:02d}-{saved:02d} - {safe_url}.md"
            (originals_dir / filename).write_text(f"[Source]({url})\n\n{text}", encoding="utf-8")
        except Exception as e:
            logger.debug(f"  Original page fetch failed for {url[:80]}: {e!r}")
            continue
    if saved:
        logger.debug(f"  Saved {saved} original page(s) from article {article_index}")


def get_completed_stages(processing_dir: Path) -> set[int]:
    path = processing_dir / "completed_stages.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            return set()
        return {int(k) for k, v in data.items() if v}
    return set()


def save_completed_stage(stage: int, processing_dir: Path) -> None:
    path = processing_dir / "completed_stages.json"
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            data = {}
    data[str(stage)] = True
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
