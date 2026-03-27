# Design Recommendations: IR Materials Research Substage

> **Статус**: реализовано. Все стадии R0–R4 имплементированы в `stages.py` и `core_support.py`. CLI-аргументы `--research-dir`, `--research-companies`, `--research-only` добавлены в `orchestrator.py`. Дефолтный workdir изменён на `Runs/{company}/`. 14 тестов покрывают Research substage. Детали реализации: `stage_r0_discover_ir()`, `stage_r1_r2_classify_and_pages()`, `stage_r3_convert()`, `stage_r4_copy_to_workdir()`, `run_research_substage()`. Отличие от дизайна: R1 и R2 объединены в одну функцию `stage_r1_r2_classify_and_pages()`.

*Выводы на основе ручной обработки IR-материалов 4 компаний: Яндекс, МТС, CrowdStrike, Anthropic*

## Контекст

Текущий пайплайн `strategy_research_copilot` (6 стадий) работает с одной компанией за раз. Стадия 2 выполняет веб-поиск, но не обрабатывает IR-материалы (годовые отчёты, инвесторские презентации, пресс-релизы, earnings calls), которые являются наиболее плотным и надёжным источником стратегической информации.

Предлагается добавить **подстадию Research** (Stage 0.5), которая:
1. **Автоматически находит и скачивает** IR-материалы компании из веба (годовые отчёты, инвесторские презентации, пресс-релизы)
2. Определяет стратегически релевантные секции PDF (фильтрует ESG/governance/аудит)
3. Конвертирует релевантные секции в **точный (faithful) Markdown** через `pdf_to_md_claude.py`
4. Передаёт полные MD-файлы в downstream стадии (НЕ сжатые саммари)

## Ключевой вывод: полный MD vs сжатый MD

### Эксперимент

Для МТС были созданы два варианта Markdown из одного PDF (Annual Report 2024, 236 стр.):

| Артефакт | Строк | Метод | Что содержит |
|----------|-------|-------|-------------|
| **Полный MD** (pdf_to_md_claude.py) | 2012 | Точная конвертация стр. 1–79 | Дословные формулировки, все цифры, все таргеты |
| **Сжатый MD** (ручная экстракция) | 295 | Переформулировка + структурирование | Ключевые факты, обобщённые метрики |
| **Итоговая стратегия** Play to Win | 225 | Генерация на базе полного MD | Фреймворк с 7 секциями |

### Что теряется при сжатии

Стратегия, построенная на полном MD, содержит данные, которых **нет** в сжатом MD:

1. **Стратегические отказы** — «Где мы НЕ играем»: Умный дом, МТС Авто, МТС Travel. Для Play to Win (Where to Play) критичны не только выборы, но и отказы.
2. **Конкретные таргеты по вертикалям** — финтех 2027: 21M клиентов, ROE 20-25%, дивиденды банка 25-50%. MWS 2030: >200B выручки. Telecom 2.0 доля в B2C: <1% → >13%.
3. **Готовые стратегические формулировки** из обращений CEO/Chairman — «отказаться от высокорисковых приобретений», «фокус на быстроокупаемых инвестициях». Эти фразы напрямую ложатся в How to Win и Management Systems.
4. **Per-vertical дифференциация** — каждая вертикаль описана своим языком с конкретной логикой (Telecom B2B: «роль провайдера Telecom API», AdTech: «единое окно»).

### Причина

При сжатии решения о том, что важно, принимаются **до** того, как известно, что потребуется для стратегии. Это преждевременная фильтрация с необратимой потерей данных. Полный MD сохраняет все факты, цифры и формулировки — модель на стадии стратегии сама выбирает нужное.

### Решение

**Downstream стадии должны получать полные MD-файлы, а не сжатые саммари.**

Саммари (`company_summaries/`) полезны как навигационный индекс для человека, но **не являются входными данными** для генерации стратегии.

---

## Выводы из ручной обработки

### 1. PDF-документы сильно различаются по структуре

| Тип документа | Примеры | Страниц | Стратегическое содержание | Шум (ESG/governance) |
|---------------|---------|---------|--------------------------|---------------------|
| Годовой отчёт | MTS 236 стр., Yandex 113 стр. | 100-300 | 30-50% страниц | 50-70% |
| Инвесторская презентация | MTS Q1'25 | 10-30 | 80-90% | 10-20% |
| Пресс-релиз (earnings) | Yandex Q4 FY24/25 | 5-15 | 90-100% | ~0% |
| Стратегический документ | Anthropic RSP | 10-30 | 100% | 0% |

**Вывод**: нужна стратегия сегментации документа — не конвертировать всё, а сначала определить TOC/структуру и выбрать релевантные секции.

### 2. Конвертировать нужно точно, но не всё

- MTS Annual Report: 236 стр., из них стратегически полезных ~80 (стр. 4-79) → 2012 строк MD
- Yandex Annual Report: 113 стр., из них полезных ~60 (стр. 6-67)
- Остальное: корпоративное управление, ESG, аудиторские заключения, юридические раскрытия

**Рекомендация**: двухпроходная обработка — (1) быстрый скан TOC/первых страниц для определения диапазона, (2) **точная (faithful) конвертация** релевантных секций через `pdf_to_md_claude.py`. Никакого промежуточного сжатия или переформулирования — downstream стадии должны видеть оригинальные формулировки документа.

### 3. Визуальные данные критичны

Инвесторские отчёты содержат:
- Графики с финансовыми KPI (выручка, EBITDA, маржинальность)
- Инфографика по продуктам (MAU, GMV, market share)
- Стратегические диаграммы (business model, ecosystem structure)
- Waterfall-диаграммы (декомпозиция выручки, profit bridge)

**Рекомендация**: `pdf_to_md_claude.py` использует мультимодальный подход (Claude с PDF rendering), что позволяет захватывать данные из графиков и инфографики. Это предпочтительнее чисто текстовой экстракции через PyMuPDF.

### 4. Саммари — навигация для человека, не вход для пайплайна

Стандартизированные саммари (`company_summaries/`) полезны для быстрого обзора и сравнения компаний человеком:

```markdown
# {Company} — Strategy Summary

## Financial Trajectory (table)
## Strategic Model (text + key metrics)
## Key Strategic Bets (numbered list)
## Business Segments (table with revenue/growth/margin)
## Competitive Advantages (list)
## Risks & Constraints (list)
```

Но для downstream стадий (Stage 5: Facts & Figures, Stage 6: Strategy) они **недостаточны** — стадии должны работать с полными MD-конвертациями.

### 5. Мультикомпанийный режим необходим

Текущий пайплайн работает с одной компанией. Для стратегического анализа часто нужен конкурентный контекст:
- Яндекс vs МТС (экосистемная конкуренция в России)
- CrowdStrike vs конкуренты (платформенная консолидация в кибербезопасности)
- Anthropic vs OpenAI/Google (подходы к AI safety)

**Рекомендация**: Research substage работает per-company, но Stage 6 (Strategy) должен иметь опцию принимать материалы нескольких компаний для cross-company analysis.

## Архитектура подстадии (реализовано)

### Входные данные
```
Runs/{company}/Materials/IR Research/
├── {company}/
│   ├── pdf/           # Оригинальные PDF
│   └── md/            # Конвертированные MD (кеш, точная конвертация)
└── company_summaries/ # Навигационные саммари (для человека, не для пайплайна)
```

### Алгоритм обработки одной компании

```
Stage R0: IR Materials Discovery & Download
  - Claude с WebSearch ищет IR-страницу компании и ключевые документы
  - Целевые документы (в порядке приоритета):
    1. Последний годовой отчёт (Annual Report / 10-K)
    2. Последняя инвесторская презентация (Investor Day / Strategy Update)
    3. Последний квартальный earnings (презентация + пресс-релиз)
    4. Стратегические документы (если есть — напр., Anthropic RSP)
  - Для каждого найденного URL: скачать PDF в {company}/pdf/
  - Кеш: если PDF с таким именем уже есть — пропустить
  - Для приватных компаний (нет IR-страницы): искать стратегические документы
    на сайте компании, блоге, в публичных репозиториях

Stage R1: Document Inventory
  - Сканировать pdf/ и md/ директории (включая вручную добавленные PDF)
  - Классифицировать документы по типу (annual report, presentation, press release, other)
  - Определить что уже конвертировано (md/ кеш)

Stage R2: Page Range Detection
  - Для каждого неконвертированного PDF:
    a) Прочитать первые 5 страниц (мультимодально) → определить TOC и структуру
    b) Определить диапазон стратегически релевантных страниц
    c) Для презентаций и пресс-релизов (<30 стр.) — конвертировать целиком
    d) Для годовых отчётов (>100 стр.) — только стратегические секции
  - Выход: JSON с диапазонами страниц для каждого PDF

Stage R3: Faithful PDF → MD Conversion
  - Конвертировать релевантные страницы через pdf_to_md_claude.py
  - Режим: ТОЧНАЯ конвертация, без сжатия и переформулирования
  - Сохранять оригинальные формулировки, все цифры, таргеты, цитаты CEO/Chairman
  - Кешировать результат в md/

Stage R4: Copy to Working Directory
  - Если `research_dir` внешний: зеркалировать PDF в `.../{company}/pdf/` и MD в `.../{company}/md/`
  - Если `research_dir` уже внутри workdir: ничего не копировать
  - Downstream стадии получают полные конвертации, не саммари
```

### Stage R0: подробный дизайн

**Подход**: Claude с инструментами WebSearch + Python-функция `download_pdf()`.

Вместо парсинга HTML IR-страниц (хрупкий подход — каждый сайт устроен по-своему) используем Claude как «умного агента», который:
1. Ищет в вебе нужные документы
2. Возвращает структурированный JSON со ссылками
3. Python-код скачивает PDF по ссылкам

> **Реализация**: `stage_r0_discover_ir()` в `stages.py`, `download_pdf()` в `core_support.py`, промпт `prompts/research_discover_ir.md`.

```python
def stage_r0_discover_ir_materials(company: str, company_dir: Path, args, logger) -> list[Path]:
    """Use Claude + WebSearch to find and download IR materials."""
    pdf_dir = company_dir / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)

    # 1. Claude находит ссылки на IR-документы
    prompt = RESEARCH_DISCOVER_IR_PROMPT.format(
        company=company,
        context=args.context or "",
    )
    response = call_claude(
        prompt,
        model=args.model or "sonnet",
        timeout=args.timeout,
        logger=logger,
        allowed_tools=["WebSearch", "WebFetch"],
    )

    # 2. Извлечь JSON с URL и метаданными
    documents = extract_json_from_response(response)
    # Ожидаемый формат:
    # [
    #   {"url": "https://...", "filename": "MTS_Annual_Report_2024.pdf",
    #    "type": "annual_report", "description": "Годовой отчёт МТС 2024"},
    #   ...
    # ]

    # 3. Скачать каждый PDF
    downloaded = []
    for doc in documents:
        pdf_path = pdf_dir / doc["filename"]
        if pdf_path.exists():
            logger.info(f"  Already cached: {doc['filename']}")
            downloaded.append(pdf_path)
            continue
        result = download_pdf(doc["url"], pdf_path, logger)
        if result:
            downloaded.append(result)

    return downloaded


def download_pdf(url: str, dest: Path, logger) -> Path | None:
    """Download a PDF file from URL."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) ..."
    }
    try:
        with requests.get(url, timeout=60, headers=headers, stream=True) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")
            # Принимаем PDF и octet-stream (некоторые серверы отдают PDF как binary)
            if not any(t in content_type.lower() for t in ["pdf", "octet-stream"]):
                logger.warning(f"  Not a PDF ({content_type}): {url[:80]}")
                return None
            with open(dest, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    f.write(chunk)
        size_mb = dest.stat().st_size / (1024 * 1024)
        logger.info(f"  Downloaded: {dest.name} ({size_mb:.1f} MB)")
        return dest
    except Exception as e:
        logger.error(f"  Download failed {url[:80]}: {e}")
        if dest.exists():
            dest.unlink()
        return None
```

**Промпт `research_discover_ir.md`:**

```
You are an IR (Investor Relations) materials researcher.

Company: {company}
Context: {context}

Your task: find and return direct download URLs for the company's key IR documents.

Search for:
1. Latest Annual Report (годовой отчёт / 10-K / annual review)
2. Latest Investor Presentation or Strategy Day materials
3. Latest quarterly earnings presentation + press release
4. Any other strategically important public documents

Search strategy:
- Start with "{company} investor relations" or "{company} IR page"
- Navigate to the IR/Investors section of the company website
- Look for direct PDF download links
- For US companies: also check SEC EDGAR for 10-K filings
- For Russian companies: check company IR page + disclosure.moex.com

Return a JSON array of objects:
[
  {{
    "url": "https://direct-link-to.pdf",
    "filename": "Company_Document_Name_Year.pdf",
    "type": "annual_report|presentation|press_release|strategic_doc",
    "description": "Brief description of the document"
  }}
]

Rules:
- Only return DIRECT links to PDF files (not HTML pages with embedded viewers)
- Prefer the most recent documents (current and previous fiscal year)
- Maximum 6 documents per company
- filename should be descriptive: Company_DocType_Year.pdf
- If the company is private (no IR page), search for public strategic documents
```

**Обработка вручную добавленных PDF:**

Stage R0 запускается **перед** R1. Если пользователь уже положил PDF в `{company}/pdf/` — R0 увидит их через кеш (`if pdf_path.exists(): skip`) и не будет скачивать дубликаты. R1 увидит все PDF — и скачанные автоматически, и добавленные вручную.

**Важно**: промпт просит Claude вернуть прямые ссылки на PDF. Не все IR-страницы дают прямые ссылки — некоторые используют JavaScript-просмотрщики. В этом случае Claude должен попытаться найти прямую ссылку через WebFetch, или пометить документ как `"url": null` с комментарием, что его нужно скачать вручную.

### Опциональная генерация саммари

Саммари (`company_summaries/`) генерируются **опционально** и служат навигационным индексом для человека:
- Позволяют быстро оценить, какие данные доступны по компании
- Полезны для cross-company сравнения «на глаз»
- **Не используются** как вход для downstream стадий

### Интеграция с основным пайплайном

```python
# В orchestrator.py добавить между Stage 0 и Stage 1:

def stage_0_5_research_materials(args, logger, prompts_dir):
    """Process IR materials from research_ir_materials/ directory."""
    research_dir = args.research_dir  # default: {project_root}/research_ir_materials
    if not research_dir.exists():
        logger.info("No research_ir_materials/ directory, skipping")
        return

    companies = [d for d in research_dir.iterdir() if d.is_dir()]
    for company_dir in companies:
        if company_dir.name == "company_summaries":
            continue
        md_files = process_company_ir_materials(company_dir, args, logger)
        if not md_files:
            continue

        # Копировать ПОЛНЫЕ MD в Runs/{company}/Materials/IR Research/
        materials_dir = args.workdir / "Materials" / "IR Research" / company_dir.name
        materials_dir.mkdir(parents=True, exist_ok=True)
        for md_path in md_files:
            shutil.copy2(md_path, materials_dir / md_path.name)
        logger.info(f"  {company_dir.name}: {len(md_files)} MD files → {materials_dir}")
```

### Промпты (реализовано)

| Промпт | Назначение |
|--------|-----------|
| `prompts/research_discover_ir.md` | Поиск IR-страницы компании и прямых ссылок на PDF (Stage R0) |
| `prompts/research_classify_document.md` | Классификация PDF по типу и определение релевантных страниц (Stage R1-R2) |

### Структура директорий (Runs/)

Все выходные файлы пайплайна сохраняются в `Runs/{company}/`, а не в корне рабочей директории:

```
strategy_research_copilot/
├── orchestrator.py
├── stages.py
├── core_support.py
├── pdf_to_md_claude.py          # Копия конвертера (auto-detected)
├── prompts/
├── research_ir_materials/       # IR-материалы (входные данные Research substage)
│   ├── mts/
│   │   ├── pdf/
│   │   └── md/                  # Кеш конвертации
│   └── yandex/
│       ├── pdf/
│       └── md/
└── Runs/                        # ВСЕ выходные данные пайплайна
    └── МТС/                     # workdir для конкретного запуска
        ├── _processing/         # Промежуточные данные, логи, completed_stages.json
        ├── Materials/
        │   └── IR Research/     # MD из Research substage
        │       └── mts/
        │           ├── MTS_Annual_Report_2024.md
        │           └── MTS_Q1_2025_Presentation.md
        ├── Stage_1_queries.md
        ├── Stage_2_research.md
        ├── ...
        └── Stage_6_strategy.md
```

**Изменение в orchestrator.py**: `--workdir` по умолчанию → `Runs/{company}/`:

```python
# Вместо:
#   default=Path.cwd()
# Новое поведение:
args.workdir = Path(__file__).parent / "Runs" / args.company
args.workdir.mkdir(parents=True, exist_ok=True)
```

Пользователь по-прежнему может переопределить: `--workdir /custom/path`.

### Конфигурация CLI

```bash
# Базовый запуск — результат в Runs/МТС/
python3 orchestrator.py "МТС"

# С IR-материалами
python3 orchestrator.py "МТС" \
  --research-dir ./research_ir_materials \
  --research-companies mts \
  --skip-search

# Кастомная рабочая директория (переопределяет Runs/)
python3 orchestrator.py "МТС" --workdir ./my_custom_dir
```

Новые аргументы:
- `--research-dir` — путь к IR-материалам (default: `{project_root}/research_ir_materials`)
- `--research-companies` — фильтр компаний для обработки (default: все)
- `--research-only` — выполнить только подстадию Research без основного пайплайна

## Ограничения и открытые вопросы

1. **Прямые ссылки на PDF не всегда доступны**: некоторые IR-страницы используют JavaScript-просмотрщики или требуют авторизацию. Claude должен пометить такие документы для ручного скачивания. SEC EDGAR (для US-компаний) и disclosure.moex.com (для российских) обычно дают прямые ссылки.
2. **PDF rendering quality**: `pdf_to_md_claude.py` использует мультимодальный Claude, что хорошо работает с презентациями и графиками. Для сложных таблиц в годовых отчётах качество зависит от PDF-рендеринга.
3. **Language handling**: IR-материалы могут быть на разных языках (русский для Яндекс/МТС, английский для CrowdStrike/Anthropic) — `pdf_to_md_claude.py` обрабатывает оба, но нужно проверить качество на CJK-языках.
4. **Incremental updates**: если PDF/MD файл уже существует — пропускать. Для пересчёта — удалить кешированный файл.
5. **Token budget**: полный MD годового отчёта (80 стр.) ≈ 2000 строк ≈ 40-60K токенов. Это может превысить бюджет одного вызова downstream стадии → в `stages.py` уже есть паттерн `_two_pass_or_direct`, который автоматически разбивает большие материалы на чанки.
6. **Стоимость**: Stage R0 (поиск) = 1 вызов Claude с WebSearch. Stage R3 (конвертация годового отчёта 80 стр. по 5 стр./чанк) = ~16 вызовов Claude. Конвертация — основная статья расходов.
7. **Приватные компании**: у Anthropic, SpaceX и т.д. нет IR-страницы. Для них Stage R0 ищет публичные стратегические документы (блог, GitHub, публикации). Качество и полнота будут ниже, чем для публичных компаний.
