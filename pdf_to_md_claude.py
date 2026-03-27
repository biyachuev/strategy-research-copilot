#!/usr/bin/env python3
"""
Конвертация PDF → Markdown через Claude CLI (Sonnet 4.6).

Скрипт:
1. Разрезает PDF на фрагменты по N страниц
2. Каждый фрагмент обрабатывает через `claude -p` (модель Sonnet 4.6, thinking включён)
3. Собирает результаты в единый .md файл
4. Все промежуточные файлы сохраняются в подпапке _processing/ (если не указан --clean)

Использование:
    python3 pdf_to_md_claude.py presentation.pdf
    python3 pdf_to_md_claude.py presentation.pdf -o result.md
    python3 pdf_to_md_claude.py presentation.pdf --clean
    python3 pdf_to_md_claude.py presentation.pdf --pages-per-chunk 5 --timeout 900
"""

import argparse
import fitz
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PAGES_PER_CHUNK = 10
CLAUDE_TIMEOUT = 600  # секунд на один фрагмент
MAX_RETRIES = 3       # максимум повторных попыток на чанк
RETRY_DELAY = 10      # секунд между попытками

CLAUDE_PROMPT = """\
Конвертируй содержимое этих PDF-страниц в Markdown.

Правила:
- Сохрани всю структуру: заголовки, подзаголовки, списки, таблицы
- Таблицы оформляй в markdown-формате (| col1 | col2 |)
- Числа и данные передавай точно, без изменений
- Не добавляй ничего от себя — только содержимое документа
- Пропускай номера страниц и колонтитулы
- Если на странице есть графики/диаграммы, опиши их кратко: [Диаграмма: описание]\
"""


# ── Аргументы CLI ─────────────────────────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Конвертация PDF → Markdown через Claude CLI (Sonnet 4.6)"
    )
    parser.add_argument(
        "pdf", type=Path,
        help="Путь к PDF-файлу"
    )
    parser.add_argument(
        "-o", "--output", type=Path, default=None,
        help="Путь к выходному .md файлу (по умолчанию: рядом с PDF, то же имя)"
    )
    parser.add_argument(
        "--clean", action="store_true",
        help="Не сохранять промежуточные файлы и лог (удалить после завершения)"
    )
    parser.add_argument(
        "--pages-per-chunk", type=int, default=PAGES_PER_CHUNK,
        help=f"Страниц на фрагмент (по умолчанию: {PAGES_PER_CHUNK})"
    )
    parser.add_argument(
        "--timeout", type=int, default=CLAUDE_TIMEOUT,
        help=f"Таймаут Claude на фрагмент, секунд (по умолчанию: {CLAUDE_TIMEOUT})"
    )
    parser.add_argument(
        "--model", default="sonnet",
        help="Модель Claude (по умолчанию: sonnet)"
    )
    parser.add_argument(
        "--pages",
        type=str,
        default=None,
        help="Диапазон страниц для обработки, например '1-79' (1-based, включительно). По умолчанию: все страницы.",
    )
    parser.add_argument(
        "--max-retries", type=int, default=MAX_RETRIES,
        help=f"Максимум повторных попыток на фрагмент (по умолчанию: {MAX_RETRIES})"
    )

    args = parser.parse_args()

    # Валидация
    args.pdf = args.pdf.resolve()
    if not args.pdf.exists():
        parser.error(f"Файл не найден: {args.pdf}")
    if not args.pdf.suffix.lower() == ".pdf":
        parser.error(f"Ожидается PDF-файл, получен: {args.pdf.suffix}")

    # Выходной файл по умолчанию — рядом с PDF
    if args.output is None:
        args.output = args.pdf.with_suffix(".md")
    else:
        args.output = args.output.resolve()

    # Папка для промежуточных файлов — уникальная для каждого PDF
    args.processing_dir = args.pdf.parent / "_processing" / args.pdf.stem
    args.log_file = args.processing_dir / "processing.log"

    return args


# ── Логирование ───────────────────────────────────────────────────────────────


def setup_logging(args: argparse.Namespace) -> logging.Logger:
    """Настройка логирования: консоль + файл (если не --clean)."""
    args.processing_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("pdf2md")
    logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter("[%(asctime)s] %(levelname)s: %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")

    # Консоль
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # Файл (только если не --clean)
    if not args.clean:
        fh = logging.FileHandler(args.log_file, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    return logger


# ── Шаг 1: нарезка PDF ───────────────────────────────────────────────────────


def split_pdf(args: argparse.Namespace,
              logger: logging.Logger) -> list[tuple[Path, int, int]]:
    """Разрезает PDF на фрагменты. Возвращает [(path, start_page, end_page), ...]."""
    logger.info(f"Открываю PDF: {args.pdf}")
    doc = fitz.open(str(args.pdf))
    total = len(doc)
    logger.info(f"Всего страниц: {total}")

    # Parse --pages: supports single range "1-79" or comma-separated "3-9,28-31,61-67"
    # All values are 1-based inclusive → converted to 0-based for PyMuPDF
    page_intervals: list[tuple[int, int]] = []  # 0-based [start, end)
    if args.pages:
        try:
            for part in args.pages.split(","):
                part = part.strip()
                if "-" in part:
                    a, b = part.split("-", 1)
                    s = max(0, int(a.strip()) - 1)
                    e = min(total, int(b.strip()))
                else:
                    s = max(0, int(part.strip()) - 1)
                    e = min(total, s + 1)
                if s < e:
                    page_intervals.append((s, e))
        except (ValueError, IndexError):
            logger.warning(f"Неверный формат --pages '{args.pages}', обрабатываю все страницы")
            page_intervals = []
    if not page_intervals:
        page_intervals = [(0, total)]
    logger.info(f"Диапазон страниц: {', '.join(f'{s+1}–{e}' for s, e in page_intervals)}")

    chunks: list[tuple[Path, int, int]] = []
    chunk_num = 0

    for interval_start, interval_end in page_intervals:
        for start in range(interval_start, interval_end, args.pages_per_chunk):
            end = min(start + args.pages_per_chunk, interval_end)
            chunk_num += 1
            chunk_path = args.processing_dir / f"chunk_{chunk_num:02d}.pdf"

            new_doc = fitz.open()
            new_doc.insert_pdf(doc, from_page=start, to_page=end - 1)
            new_doc.save(str(chunk_path))
            new_doc.close()

            chunks.append((chunk_path, start + 1, end))
            logger.info(f"  Создан {chunk_path.name} (стр. {start + 1}–{end})")

    doc.close()
    logger.info(f"Нарезка завершена: {len(chunks)} фрагментов")
    return chunks


# ── Шаг 2: обработка через Claude CLI ────────────────────────────────────────


def _extract_text_from_stream_json(raw: str) -> str:
    """Extract all assistant text blocks from claude --output-format stream-json --verbose output."""
    text_parts: list[str] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if obj.get("type") == "assistant":
                for block in obj.get("message", {}).get("content", []):
                    if block.get("type") == "text":
                        text_parts.append(block["text"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
    return "\n".join(text_parts)


def _is_md_content_valid(text: str, min_chars: int = 100) -> bool:
    """Проверяет, что текст содержит реальный контент, а не только HTML-комментарии."""
    stripped = text.strip()
    if not stripped:
        return False
    import re
    without_comments = re.sub(r"<!--.*?-->", "", stripped, flags=re.DOTALL).strip()
    return len(without_comments) >= min_chars


def process_chunk(chunk_path: Path, start_page: int, end_page: int,
                  chunk_idx: int, total_chunks: int,
                  args: argparse.Namespace,
                  logger: logging.Logger) -> Path | None:
    """Обрабатывает один PDF-фрагмент через Claude CLI с повторными попытками.

    Возвращает путь к .md или None.
    """
    md_path = chunk_path.with_suffix(".md")
    max_retries = getattr(args, "max_retries", MAX_RETRIES)

    prompt = (
        f"Прочитай PDF-файл по пути: {chunk_path}\n\n"
        f"{CLAUDE_PROMPT}"
    )

    claude_bin = shutil.which("claude")
    if not claude_bin:
        logger.error("claude executable not found in PATH")
        return None

    for attempt in range(1, max_retries + 1):
        prefix = f"[{chunk_idx}/{total_chunks}]"
        if attempt > 1:
            prefix = f"[{chunk_idx}/{total_chunks}, попытка {attempt}/{max_retries}]"

        logger.info(
            f"{prefix} Обработка {chunk_path.name} "
            f"(стр. {start_page}–{end_page})..."
        )

        t0 = time.time()
        try:
            result = subprocess.run(
                [
                    claude_bin, "-p", prompt,
                    "--model", args.model,
                    "--output-format", "stream-json",
                    "--verbose",
                    "--allowedTools", "Read",
                ],
                capture_output=True,
                timeout=args.timeout,
                env={**os.environ, "DISABLE_AUTOUPDATER": "1"},
            )

            elapsed = time.time() - t0

            if result.returncode != 0:
                stderr = result.stderr.decode("utf-8", errors="replace").strip()
                logger.error(
                    f"{prefix} Claude вернул код {result.returncode} "
                    f"для {chunk_path.name} ({elapsed:.1f}с)"
                )
                logger.debug(f"  stderr: {stderr}")
                if attempt < max_retries:
                    logger.info(f"{prefix} Повтор через {RETRY_DELAY}с...")
                    time.sleep(RETRY_DELAY)
                    continue
                return None

            raw_output = result.stdout.decode("utf-8", errors="replace")
            md_content = _extract_text_from_stream_json(raw_output)

            if not _is_md_content_valid(md_content):
                logger.warning(
                    f"{prefix} Пустой или невалидный ответ для {chunk_path.name} "
                    f"({len(md_content)} символов, {elapsed:.1f}с)"
                )
                if attempt < max_retries:
                    logger.info(f"{prefix} Повтор через {RETRY_DELAY}с...")
                    time.sleep(RETRY_DELAY)
                    continue
                return None

            md_path.write_text(md_content, encoding="utf-8")
            logger.info(
                f"{prefix} Готово {md_path.name} — "
                f"{len(md_content)} символов, {elapsed:.1f}с"
            )
            return md_path

        except subprocess.TimeoutExpired:
            logger.error(
                f"{prefix} Таймаут ({args.timeout}с) "
                f"для {chunk_path.name}"
            )
            if attempt < max_retries:
                logger.info(f"{prefix} Повтор через {RETRY_DELAY}с...")
                time.sleep(RETRY_DELAY)
                continue
            return None
        except Exception as e:
            elapsed = time.time() - t0
            logger.error(
                f"{prefix} Ошибка при обработке "
                f"{chunk_path.name}: {e} ({elapsed:.1f}с)"
            )
            if attempt < max_retries:
                logger.info(f"{prefix} Повтор через {RETRY_DELAY}с...")
                time.sleep(RETRY_DELAY)
                continue
            return None

    return None


# ── Шаг 3: сборка финального MD ──────────────────────────────────────────────


def assemble_markdown(chunks: list[tuple[Path, int, int]],
                      args: argparse.Namespace,
                      logger: logging.Logger) -> int:
    """Собирает все chunk_XX.md в единый файл. Возвращает число неудачных чанков.

    Если все чанки провалились — выходной файл НЕ создаётся (или удаляется).
    Если часть провалилась — файл создаётся только с успешными фрагментами.
    """
    logger.info("Сборка итогового Markdown...")
    parts: list[str] = []
    success = 0
    failed = 0

    for chunk_path, start_page, end_page in chunks:
        md_path = chunk_path.with_suffix(".md")
        if md_path.exists() and _is_md_content_valid(md_path.read_text(encoding="utf-8")):
            content = md_path.read_text(encoding="utf-8").strip()
            parts.append(f"<!-- Страницы {start_page}–{end_page} -->\n\n{content}")
            success += 1
        else:
            parts.append(
                f"<!-- Страницы {start_page}–{end_page} — "
                f"ОШИБКА ОБРАБОТКИ, см. лог -->"
            )
            failed += 1

    if success == 0:
        logger.error(f"Все {failed} фрагментов провалились — выходной файл не создан")
        if args.output.exists():
            args.output.unlink()
        return failed

    args.output.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    logger.info(f"Итоговый файл: {args.output}")
    logger.info(f"Успешно: {success}/{success + failed}, ошибок: {failed}")
    return failed


# ── Очистка ───────────────────────────────────────────────────────────────────


def cleanup(args: argparse.Namespace, logger: logging.Logger) -> None:
    """Удаляет папку _processing/<pdf_stem>/ с промежуточными файлами."""
    if args.processing_dir.exists():
        shutil.rmtree(args.processing_dir)
        logger.info(f"Промежуточные файлы удалены: {args.processing_dir}")
    # Remove parent _processing/ if empty
    parent = args.processing_dir.parent
    if parent.name == "_processing" and parent.exists():
        try:
            parent.rmdir()  # only succeeds if empty
        except OSError:
            pass


# ── Main ──────────────────────────────────────────────────────────────────────


def main() -> None:
    args = parse_args()
    logger = setup_logging(args)

    logger.info("=" * 60)
    logger.info("PDF → Markdown через Claude CLI")
    logger.info(f"Вход:  {args.pdf}")
    logger.info(f"Выход: {args.output}")
    logger.info(f"Режим: {'clean (без промежуточных файлов)' if args.clean else 'debug (с логом и промежуточными файлами)'}")
    logger.info("=" * 60)

    t_total = time.time()

    # 1. Нарезка
    chunks = split_pdf(args, logger)

    # 2. Обработка
    total_chunks = len(chunks)
    for i, (chunk_path, start_page, end_page) in enumerate(chunks, 1):
        md_path = chunk_path.with_suffix(".md")
        if md_path.exists() and _is_md_content_valid(md_path.read_text(encoding="utf-8")):
            logger.info(
                f"[{i}/{total_chunks}] {md_path.name} уже существует, пропускаю"
            )
            continue
        elif md_path.exists():
            logger.warning(
                f"[{i}/{total_chunks}] {md_path.name} пуст или невалиден, переконвертирую"
            )
            md_path.unlink()
        process_chunk(chunk_path, start_page, end_page, i, total_chunks, args, logger)

    # 3. Сборка
    failed_chunks = assemble_markdown(chunks, args, logger)

    # 4. Очистка (если --clean)
    if args.clean:
        cleanup(args, logger)

    elapsed_total = time.time() - t_total
    logger.info(f"Общее время: {elapsed_total / 60:.1f} мин")
    if not args.clean:
        logger.info(f"Лог: {args.log_file}")
        logger.info(f"Промежуточные файлы: {args.processing_dir}")
    logger.info("Готово!")

    if failed_chunks:
        sys.exit(1)


if __name__ == "__main__":
    main()
