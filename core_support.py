#!/usr/bin/env python3
"""
Shared support layer for Strategy Research CoPilot 2.0.

This module holds constants, Claude I/O helpers, corpus handling, conversion,
resume state, and lightweight contract validation.
"""

import hashlib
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
from datetime import datetime, timezone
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
    """Sanity-check Stage 1 output volume.

    Bounds are deliberately wider than the prompt's stated range so a +1/-1 wobble
    around the target doesn't kill the run. Lower bound = "did the model actually
    cover the mandatory items"; upper bound = "did the model not run away".
    """
    if not queries:
        return False
    if search_engine == "claude":
        # Prompt asks for 13-16 themes. Accept 11-20: covers mandatory items
        # (13) with two-item slack on the floor (model occasionally collapses two
        # closely related buckets) and four on the ceiling (jurisdiction overflow).
        return 11 <= len(queries) <= 20
    if search_engine == "ddg":
        # Prompt asks for 22-35 queries. Accept 18-45: floor handles INT-jurisdiction
        # company (~23 mandatory) with mild wobble; ceiling handles RU multi-segment
        # (~32 mandatory) with optional refinements.
        return 18 <= len(queries) <= 45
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


# ── LLM artifact body sanitization ─────────────────────────────────────────────
# Claude's Stage 5/6 outputs occasionally include conversational wrappers around
# the actual markdown document: preamble like "I'll read all files..." before
# the first H1, outer ```markdown ... ``` fences, and trailing permission-asking
# paragraphs like "Approve writing the file?". `strip_llm_conversational_wrappers`
# removes these so canonical artifacts contain only the document itself.

_CONVERSATIONAL_KEYWORDS_LOWER: tuple[str, ...] = (
    # Narrow, self-referential file-write narration. These are extremely unlikely
    # to occur in legitimate strategy/facts content.
    "одобрите запись",
    "одобрите сохранение",
    "approve writing",
    "approve the write",
    "approve saving",
    "permission to write",
    "permission to save",
    "save the file",
    "write the file",
    "выведу его в чат",
    "вывести в чат",
    "output to chat",
)

_MARKDOWN_STRUCTURE_PREFIXES: tuple[str, ...] = (
    "#", "|", "[^", ">", "```", "* ", "- ", "+ ",
)
_NUMBERED_LIST_RE = re.compile(r"^\d+\.\s")
# Italic-wrapped single-line closure (legitimate document footer).
_ITALIC_LINE_RE = re.compile(r"^[_*][^_*].*[^_*\s][_*]$")


def _llm_wrapper_is_structural_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if any(stripped.startswith(p) for p in _MARKDOWN_STRUCTURE_PREFIXES):
        return True
    if _NUMBERED_LIST_RE.match(stripped):
        return True
    if _ITALIC_LINE_RE.match(stripped):
        return True
    return False


def _llm_wrapper_strip_leading_preamble(text: str) -> str:
    """Discard lines before the first H1 or opening code fence."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("# ") or stripped.startswith("```"):
            return "\n".join(lines[i:])
    return text  # No anchor found — leave the input alone for safety.


def _llm_wrapper_unwrap_outer_fence(text: str) -> str:
    """If the whole document is wrapped in ```markdown / ``` fences, unwrap it."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return text
    lines = stripped.split("\n")
    if lines[0].strip() not in ("```markdown", "```"):
        return text
    if lines[-1].strip() != "```":
        return text
    return "\n".join(lines[1:-1])


def _llm_wrapper_strip_trailing(text: str) -> str:
    """Strip trailing conversational paragraphs, HR separators, stranded fences."""
    lines = text.rstrip("\n").split("\n")
    while lines:
        while lines and lines[-1].strip() == "":
            lines.pop()
        if not lines:
            break
        last_stripped = lines[-1].strip()
        if last_stripped in ("```", "```markdown"):
            lines.pop()
            continue
        if last_stripped in ("---", "***", "___"):
            lines.pop()
            continue
        end = len(lines)
        start = end
        while start > 0 and lines[start - 1].strip() != "":
            start -= 1
        para_lines = lines[start:end]
        if any(_llm_wrapper_is_structural_line(ln) for ln in para_lines):
            break
        para_text = " ".join(ln.strip() for ln in para_lines).lower()
        if not any(kw in para_text for kw in _CONVERSATIONAL_KEYWORDS_LOWER):
            break
        del lines[start:end]
    return "\n".join(lines)


def _llm_wrapper_strip_orphan_opening_fence(text: str) -> str:
    """Drop a leading ``` fence opener with no matching closer.

    The trailing pass may strip a stranded closing fence; if the document
    still opens with the outer wrapping fence and no other fence follows,
    the opener is now orphaned and must be removed so the body isn't left
    visually half-wrapped. Conservative: if ANY later line starts with ```,
    leave the opener alone to avoid destroying legitimate inner code blocks.
    """
    lines = text.lstrip("\n").split("\n")
    if not lines or lines[0].strip() not in ("```markdown", "```"):
        return text
    for ln in lines[1:]:
        if ln.strip().startswith("```"):
            return text  # Some fence follows — preserve to avoid data loss.
    rest = lines[1:]
    while rest and rest[0].strip() == "":
        rest.pop(0)
    return "\n".join(rest)


def strip_llm_conversational_wrappers(text: str) -> str:
    """Remove LLM conversational preamble/postscript from a markdown artifact.

    Handles three observed defects in Stage 5 (Facts and Figures) and Stage 6
    (Strategy) outputs:

    - Leading prose before the first ``# `` H1 heading or opening
      ``` ```markdown ``` ``` fence (e.g. "I'll read all files...").
    - Outer ``` ```markdown ... ``` ``` fences wrapping the whole document.
    - Trailing conversational paragraphs containing self-referential file-write
      narration ("Approve writing the file?" / "Одобрите запись"),
      trailing HR separators, and stranded closing code fences.

    Safe-by-default: if no H1 / fence opener is found, the input is returned
    unchanged so a structurally valid markdown is never silently destroyed.
    """
    if not text:
        return text
    cleaned = _llm_wrapper_strip_leading_preamble(text)
    cleaned = _llm_wrapper_unwrap_outer_fence(cleaned)
    # After unwrapping, prose may still sit between the inner fence and the H1.
    cleaned = _llm_wrapper_strip_leading_preamble(cleaned)
    cleaned = _llm_wrapper_strip_trailing(cleaned)
    # Trailing strip may leave an orphan opening fence at the top (closing
    # fence removed as part of conversational trailer) — clean that up.
    cleaned = _llm_wrapper_strip_orphan_opening_fence(cleaned)
    return cleaned.rstrip("\n") + "\n"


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
    check_sequential_numbering: bool = False,
) -> tuple[bool, list[str]]:
    """Validate structural citation requirements for generated markdown artifacts.

    ``check_sequential_numbering`` is opt-in (T47, Phase 4.6 microfix): when
    enabled, flags gaps inside the [min..max] range of footnote refs. Off by
    default because gaps may be legit (intermediate footnote deleted during
    editing) and Stage 5 generation shouldn't trigger a retry on this alone.
    Stage 8b pre/post check uses it diff-style — gap in `pre` cancels gap in
    `post`, so it never blocks apply-mode on pre-existing gaps.
    """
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

    if check_sequential_numbering and fn_refs:
        expected = set(range(min(fn_refs), max(fn_refs) + 1))
        missing_nums = sorted(expected - set(fn_refs))
        if missing_nums:
            issues.append(f"footnote numbering gap: missing {missing_nums}")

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
            "You are in Claude WebSearch mode. Return 13-16 broad research themes as a JSON array of strings. "
            "Do not return DDG-style keyword queries."
        )
    return (
        "You are in DuckDuckGo mode. Return 22-35 concrete search-engine queries as a JSON array of strings. "
        "Do not return broad research themes."
    )


# ── Stage 1: jurisdiction routing ─────────────────────────────────────────────
# The Stage 1 prompt used to embed both Russian-specific and International-specific
# source lists side-by-side and ask the model to pick. That bloated the prompt and
# wasted tokens on the irrelevant block. Instead, we detect jurisdiction in Python
# and inject only the relevant source list into the prompt.

_CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")
_RU_HINTS = (
    "россия", "россии", "российск", "рф", "снг", "russia", "russian",
    ".ru", "moex", "цбр",
)


def _detect_jurisdiction(company: str, parent_company: str | None, context: str | None) -> str:
    """Decide whether to pull Russian or International source lists for Stage 1.

    Heuristic:
      - Cyrillic in ``company`` or ``parent_company`` → Russian. The entity name
        itself being in Cyrillic is a strong, intent-revealing signal.
      - For ``context``, Cyrillic alone is NOT enough: Russian-speaking users
        routinely write notes in Russian about non-Russian companies (e.g. Apple
        with --context "фокус на облачных сервисах"). We require an explicit RU
        hint substring (Россия / РФ / СНГ / .ru / MOEX / ЦБР) anywhere in the blob.
      - Otherwise International.

    Tradeoff: this leans toward "international" when the signal is ambiguous, on
    the assumption that the international source list is the broader default and
    a false negative just means missing some specialised RU disclosure sources
    (which the user can fix by including "Россия" in --context).
    """
    name_blob = " ".join(filter(None, [company, parent_company or ""]))
    if _CYRILLIC_RE.search(name_blob):
        return "russian"
    full_blob = " ".join(filter(None, [name_blob, context or ""])).lower()
    if any(hint in full_blob for hint in _RU_HINTS):
        return "russian"
    return "international"


_CLAUDE_RU_SOURCES_BLOCK = """\
**Required (Russian-jurisdiction sources):**
- **IT-status corporate disclosure** — `docs.<domain>/ao-<slug>-it-kompaniya` or similar; lists own software & databases for tax-status purposes. Also federal registry: `reestr.minsvyaz.ru` / `reestr.digital.gov.ru`.
- **Vacancies on hh.ru** as a complement: `site:hh.ru "{company}"`, plus Habr Career: `site:career.habr.com "{company}"`.
- **Disclosure aggregators**: `e-disclosure.ru`, `disclosure.moex.com`.
- **Russian rating agency releases (NOT just rating decisions)**: `raexpert.ru/releases/`, `acra-ratings.ru/press-releases/`, `nra-ratings.ru/`. Releases contain dense analyst commentary on strategy and positioning.
- **ЦБ РФ regulator card** (for licensed financial entities — banks, NBFIs, insurers, asset managers): `cbr.ru/finorg/foinfo/?ogrn=<OGRN>`, also try `site:cbr.ru/finorg "{company}"`. Authoritative regulator data: license number, ownership, capital, key dates.
- **ЦБ РФ press releases** — `site:cbr.ru/press "{company}"`. Broader than `/finorg/`: license events, regulatory actions, sector reviews, official statements about the entity.
- **Banki.ru — customer reviews and reputation** (for RU banks / NBFIs / insurers): `site:banki.ru/services/responses/bank "{company}"`. **Primary source for counter-signals**: customer complaints, blockings under 115-FZ, negative reviews. Also `banki.ru/banks/bank/<slug>/` for independent financial scorecards.
- **Smart-Lab** (independent retail-investor blog with dense financial analysis — strong antidote to company-controlled material): `site:smart-lab.ru "{company}"`.
- **Cbonds** (Russian fixed-income / bonds / credit market data and news — for any bond-issuing entity): `site:cbonds.ru "{company}"`.
- **Markswebb specific research reports** (NOT just generic "Markswebb") — both domains used: `site:markswebb.com/research "{company}"`, `site:markswebb.ru/report "{company}"`. Plus industry-specific reports: `markswebb <industry> rank <year>` (e.g. "Business Online Banking Rank 2024"). Primary UX research source for RU banking/fintech.
- **RuWiki** (Russian Wikipedia alternative — sometimes better RU-specific coverage): `site:ruwiki.ru "{company}"`.
- **Other industry rankings**: Frank RG, BIBR.
"""

_CLAUDE_INT_SOURCES_BLOCK = """\
**Required (International-jurisdiction sources):**
- **SEC filings (US-listed)** — 10-K Item 1 (Business), 10-K Item 1A (Risk Factors), DEF 14A proxy statement. SEC EDGAR full-text search.
- **Annual integrated reports / capital markets day decks** (EU/UK/APAC public companies).
- **ESG / sustainability reports** — often reveal operating model and stakeholder priorities.
- **Vacancies on LinkedIn Jobs, Glassdoor, Indeed** — plus `careers.<domain>` / `jobs.<domain>`.
- **International rating agency press releases** — Moody's, S&P Global Ratings, Fitch Ratings.
- **Industry analyst notes** — Gartner, Forrester, IDC (where relevant).
"""

_DDG_RU_SOURCES_BLOCK = """\
**Russian-jurisdiction queries (always include):**
- `site:hh.ru "{company}"`, `site:career.habr.com "{company}"`
- `site:reestr.minsvyaz.ru "{company}"`, `site:reestr.digital.gov.ru "{company}"`
- `site:raexpert.ru/releases "{company}"`, `site:acra-ratings.ru/press-releases "{company}"`
- `site:e-disclosure.ru "{company}"`, `site:disclosure.moex.com "{company}"`
- `site:cbr.ru/finorg "{company}"` (для лицензированных финансовых организаций)
- `site:cbr.ru/press "{company}"` (пресс-релизы ЦБ — лицензии, регуляторные действия)
- `site:banki.ru/banks/bank "{company}"` (рейтинги/финансовые показатели для банков)
- `site:smart-lab.ru "{company}"` (независимый финансовый анализ)
- `site:cbonds.ru "{company}"` (для эмитентов облигаций)
- `site:markswebb.com/research "{company}"`, `site:markswebb.ru/report "{company}"`, `markswebb <industry> rank <year>`
- `site:ruwiki.ru "{company}"`
- `{company} карьера культура ценности`

**Russian-language disconfirming queries (always include):**
- `"{company}" иск OR штраф OR расследование`
- `"{company}" жалобы OR недовольство клиентов`
- `"{company}" сокращения OR увольнения`
- `"{company}" провалила OR не достигла`
- `site:banki.ru/services/responses/bank "{company}"` (отзывы клиентов — primary source for counter-signals: блокировки, негатив, 115-ФЗ)
"""

_DDG_INT_SOURCES_BLOCK = """\
**International-jurisdiction queries (always include):**
- `site:linkedin.com/jobs "{company}"`, `site:glassdoor.com "{company}"`
- `site:sec.gov "{company}" 10-K` (for US-listed)
- `site:moodys.com OR site:spglobal.com OR site:fitchratings.com "{company}"`
- `"{company}" annual report integrated report ESG`
"""


def _build_jurisdiction_blocks(jurisdiction: str, company: str) -> tuple[str, str]:
    """Return ``(claude_block, ddg_block)`` for the resolved jurisdiction.

    Each block is a chunk of markdown listing jurisdiction-specific sources to be
    interpolated into the matching mode section of the Stage 1 prompt template.
    The ``{company}`` placeholder is substituted here so only one round of
    ``str.format`` happens at the call site (avoiding KeyError on stray braces).
    """
    if jurisdiction == "russian":
        claude_block = _CLAUDE_RU_SOURCES_BLOCK
        ddg_block = _DDG_RU_SOURCES_BLOCK
    else:
        claude_block = _CLAUDE_INT_SOURCES_BLOCK
        ddg_block = _DDG_INT_SOURCES_BLOCK
    return (
        claude_block.replace("{company}", company),
        ddg_block.replace("{company}", company),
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


def collect_materials(
    workdir: Path,
    extensions: set[str] | None = None,
    *,
    exclude_dirs: set[str] | None = None,
) -> list[Path]:
    """Collect markdown source files for analytical stages.

    ``exclude_dirs`` is a set of directory names to skip on top of the always-excluded
    generated outputs (e.g., pass ``{DIR_ANALYTICS}`` for Stage 5 so it doesn't re-ingest
    its own previous output during a rerun).
    """
    if extensions is None:
        extensions = {".md"}
    excluded: set[str] = set(exclude_dirs) if exclude_dirs else set()
    result = []
    for p in workdir.rglob("*"):
        try:
            rel_parts = p.relative_to(workdir).parts
        except ValueError:
            rel_parts = p.parts
        if any(
            part in (DIR_PROCESSING, "__pycache__", "prompts")
            or part in _GENERATED_OUTPUT_DIR_NAMES
            or part in excluded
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


_HEADING_RE = re.compile(r"^(#{1,6}\s+\S.*)$", re.MULTILINE)


def _split_markdown_text(text: str, max_chars: int) -> list[str]:
    """Split markdown into pieces no larger than ``max_chars``, preferring heading boundaries."""
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]

    matches = list(_HEADING_RE.finditer(text))
    if matches:
        boundaries: list[int] = []
        if matches[0].start() > 0:
            boundaries.append(0)
        boundaries.extend(m.start() for m in matches)
        boundaries.append(len(text))
        sections = [text[boundaries[i]:boundaries[i + 1]] for i in range(len(boundaries) - 1)]

        merged: list[str] = []
        current = ""
        for sec in sections:
            if current and len(current) + len(sec) > max_chars:
                merged.append(current)
                current = sec
            else:
                current += sec
        if current:
            merged.append(current)

        result: list[str] = []
        for piece in merged:
            if len(piece) <= max_chars:
                result.append(piece)
            else:
                result.extend(_split_markdown_by_lines(piece, max_chars))
        return [p for p in result if p.strip()]
    return _split_markdown_by_lines(text, max_chars)


def _hard_slice(text: str, max_chars: int) -> list[str]:
    """Split *text* into fixed-size chunks of at most *max_chars* characters."""
    if max_chars <= 0 or len(text) <= max_chars:
        return [text] if text else []
    return [text[i:i + max_chars] for i in range(0, len(text), max_chars)]


def _split_markdown_by_lines(text: str, max_chars: int) -> list[str]:
    """Split *text* on newline boundaries; hard-slice any single line that exceeds *max_chars*.

    Without the hard-slice fallback, a single line longer than ``max_chars`` would be
    emitted unchanged and break the contract advertised by ``_split_markdown_text``
    (pieces no larger than ``max_chars``).
    """
    if max_chars <= 0:
        return [text]
    parts: list[str] = []
    current = ""
    for line in text.split("\n"):
        # If the line itself exceeds the budget, flush current and hard-slice the line.
        if len(line) > max_chars:
            if current:
                parts.append(current)
                current = ""
            parts.extend(_hard_slice(line, max_chars))
            continue
        addition = (("\n" + line) if current else line)
        if current and len(current) + len(addition) > max_chars:
            parts.append(current)
            current = line
        else:
            current = current + addition if current else line
    if current:
        parts.append(current)
    return [p for p in parts if p.strip()]


_SPLIT_ALIASES_FILENAME = "_split_aliases.json"


def split_large_markdown_files(
    file_paths: list[Path],
    max_chars: int,
    split_dir: Path,
) -> tuple[list[Path], dict[str, str]]:
    """Pre-split markdown files larger than ``max_chars`` into smaller pieces.

    Splits are written into ``split_dir`` (named ``<stem>__partNN.md``) so downstream
    chunking can group them with other small files. Files at or below ``max_chars``,
    files that fail to split into >1 piece, and non-markdown files are returned as-is.

    Each split file gets a header comment identifying the original source so a model
    that reads the chunk has explicit context about which file the content came from.

    Returns a tuple of:
      - the resolved file list (originals or split parts)
      - an alias map ``{split_basename: original_basename}`` so downstream Pass 1
        outputs that cite split filenames can be rewritten back to the original.
        The map is also persisted to ``split_dir/_split_aliases.json`` for resume.
    """
    alias_map: dict[str, str] = {}
    if max_chars <= 0:
        return list(file_paths), alias_map
    split_dir.mkdir(parents=True, exist_ok=True)
    result: list[Path] = []
    for p in file_paths:
        try:
            size = p.stat().st_size
        except OSError:
            result.append(p)
            continue
        if size <= max_chars or p.suffix.lower() != ".md":
            result.append(p)
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            result.append(p)
            continue
        parts = _split_markdown_text(text, max_chars)
        if len(parts) <= 1:
            result.append(p)
            continue
        total_parts = len(parts)
        wrote_any = False
        for i, part_text in enumerate(parts, 1):
            split_path = split_dir / f"{p.stem}__part{i:02d}.md"
            header = (
                f"<!-- Source: {p.name} (part {i}/{total_parts}) -->\n"
                f"<!-- Cite this content as `{p.name}`, NOT as `{split_path.name}` -->\n\n"
            )
            try:
                split_path.write_text(header + part_text, encoding="utf-8")
            except OSError:
                result.append(p)
                wrote_any = False
                break
            wrote_any = True
            result.append(split_path)
            alias_map[split_path.name] = p.name
        if wrote_any and alias_map:
            try:
                aliases_path = split_dir / _SPLIT_ALIASES_FILENAME
                # Merge with any prior aliases (resume across runs that split different files).
                existing: dict[str, str] = {}
                if aliases_path.exists():
                    try:
                        existing = json.loads(aliases_path.read_text(encoding="utf-8"))
                        if not isinstance(existing, dict):
                            existing = {}
                    except (json.JSONDecodeError, OSError):
                        existing = {}
                existing.update(alias_map)
                aliases_path.write_text(
                    json.dumps(existing, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except OSError:
                pass
    return result, alias_map


_SPLIT_FILENAME_PATTERN = re.compile(r"\b([^\s\[\]`,./\\]+?)__part\d{2,}(\.md)\b")


def rewrite_split_filenames(text: str, alias_map: dict[str, str]) -> str:
    """Rewrite ``foo__partNN.md`` references back to the original ``foo.md``.

    Used after Pass 1 extraction so ``[SRC: ...]`` tags emitted by the model against
    split chunk filenames don't leak into Stage 5/6 outputs and get rejected by
    citation validation (which knows only the original corpus filenames).

    Falls back to the regex even when ``alias_map`` is empty so naïve `__partNN.md`
    references from a model with stale context still get normalised.
    """
    if not text:
        return text

    def _resolve(stem: str, ext: str) -> str:
        candidate = f"{stem}{ext}"  # e.g., "foo.md"
        # Prefer the alias map if it knows this split; otherwise fall back to the stem.
        for split_name, original in alias_map.items():
            if split_name.startswith(stem + "__part"):
                return original
        return candidate

    def _sub(match: re.Match) -> str:
        return _resolve(match.group(1), match.group(2))

    return _SPLIT_FILENAME_PATTERN.sub(_sub, text)


def _file_content_hash(path: Path) -> str:
    """Stable content hash for a file. ``""`` on read error so callers stay deterministic."""
    try:
        h = hashlib.sha1()
        with path.open("rb") as f:
            while True:
                block = f.read(65536)
                if not block:
                    break
                h.update(block)
        return h.hexdigest()
    except OSError:
        return ""


def chunk_fingerprint(
    chunks: list[list[Path]],
    extra: str | None = None,
) -> str:
    """Stable short hash over chunk content + chunking layout, plus optional ``extra``.

    The fingerprint is intentionally content-aware so the Pass 1 cache invalidates when:
      - any input file's bytes change (even if the size stays the same), or
      - any cross-cutting parameter encoded in ``extra`` changes (e.g. prompt template,
        model, effort, language).

    File ``mtime`` is *not* included — re-saving a file with identical content shouldn't
    bust the cache. Position in the chunk list and chunk boundaries DO affect the hash,
    because Pass 1 indexes results by chunk number.
    """
    h = hashlib.sha1()
    if extra:
        h.update(b"extra:")
        h.update(extra.encode("utf-8"))
        h.update(b"\n")
    for chunk in chunks:
        for p in chunk:
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            content_hash = _file_content_hash(p)
            h.update(f"{p.name}:{size}:{content_hash}\n".encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()[:16]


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
        with requests.get(url, timeout=600, headers=headers, stream=True) as resp:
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


# Args fields persisted to run_args.json for reproducibility. We list them
# explicitly (rather than dumping vars(args) wholesale) so:
#   - operational/internal fields (debug, processing_dir, _warn_optimal_claude)
#     don't pollute the artefact;
#   - any new CLI flag is a deliberate "include in reproducibility record" decision.
_RUN_ARGS_FIELDS = (
    "company",
    "parent_company",
    "context",
    "workdir",
    "research_dir",
    "research_companies",
    "language",
    "quality",
    "model",
    "search_engine",
    "skip_search",
    "skip_research",
    "research_only",
    "enable_stage_4",
    "auto_delete_profiles",
    "from_stage",
    "max_articles",
    "timeout",
    "max_context_chars",
    "chunk_size",
    "research_workers",
    "download_workers",
    "future_timeout",
    "http_max_bytes",
    "pass1_workers",
    "stage4_workers",
    "stage4_min_local_files",
    "r0_claude_timeout",
    "ir_domain",
    "ir_url",
    "ir_pdf_url",
    "pdf_converter",
    "clean",
    "no_consistency_review",
    "strict_consistency",
    "accept_high_severity",
    "review_stage_5",
    "apply_patches",
)


def _jsonable(value):
    """Convert argparse values that aren't natively JSON-serializable (Path, etc.)."""
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


def write_run_args(args: Namespace, processing_dir: Path) -> None:
    """Persist resolved run arguments to ``_processing/run_args.json``.

    Why: --context (and other flags) are not part of the startup banner, so a
    completed run leaves no trace of how it was invoked. That breaks reproducibility
    — re-running a months-old analysis required digging through shell history.
    Writing every CLI parameter to disk at the start of each run makes the
    invocation an artifact, separate from the per-stage ``run_manifest.json``
    audit trail.

    The file is overwritten on every run (most recent invocation wins). Each entry
    is timestamped so a chain of edits / resumes / re-runs against the same workdir
    is at least dateable.
    """
    processing_dir.mkdir(parents=True, exist_ok=True)
    payload: dict = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    for field in _RUN_ARGS_FIELDS:
        if hasattr(args, field):
            payload[field] = _jsonable(getattr(args, field))
    path = processing_dir / "run_args.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def update_run_manifest(
    stage: int,
    args: Namespace,
    processing_dir: Path,
    *,
    materials_fingerprint: str | None = None,
) -> None:
    """Append a per-stage record (model, search_mode, params, timestamp) to ``run_manifest.json``.

    Why: Stage 7 (and downstream consumers of artifacts) need a way to tell whether the
    strategy on disk reflects the current corpus and parameters. The manifest is the
    audit trail that lets an operator (or a future Stage 7 staleness check) reason about
    that without re-running everything.
    """
    processing_dir.mkdir(parents=True, exist_ok=True)
    path = processing_dir / "run_manifest.json"
    data: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            data = {}
    runs = data.setdefault("runs", [])
    if not isinstance(runs, list):
        runs = []
        data["runs"] = runs
    runs.append({
        "stage": stage,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()),
        "model": getattr(args, "model", None),
        "quality": getattr(args, "quality", None),
        "search_engine": "off" if getattr(args, "skip_search", False) else getattr(args, "search_engine", None),
        "language": getattr(args, "language", None),
        "from_stage": getattr(args, "from_stage", 0),
        "materials_fingerprint": materials_fingerprint,
    })
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def clear_completed_from_stage(stage: int, processing_dir: Path) -> None:
    """Drop completed-stage markers for all stages >= ``stage``.

    Why: ``--from-stage N`` must rerun stage N even if a previous run already
    marked it completed; otherwise the resume condition silently skips it.
    """
    path = processing_dir / "completed_stages.json"
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return
    if not isinstance(data, dict):
        return
    pruned: dict[str, object] = {}
    for k, v in data.items():
        try:
            if int(k) < stage:
                pruned[k] = v
        except (TypeError, ValueError):
            pruned[k] = v
    path.write_text(json.dumps(pruned, ensure_ascii=False, indent=2), encoding="utf-8")
