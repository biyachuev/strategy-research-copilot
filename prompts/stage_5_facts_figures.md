# Stage 5: Facts and Figures

## Purpose
Extract all quantitative data and key facts into one structured document.

## Input Context
- Company name: `{company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory

## Task

Collect **ALL** quantitative statements and key facts for `{company}` from the provided materials.

## Output Format

```markdown
# Facts and Figures: {company}
```

### Structure by Thematic Sections (numbered)

```
## 1. General Metrics (financial: revenue, profit, ROE, NIM, CIR, capital ratios, ratings)
## 2. Market Position
   ### 2.1 National-level shares
   ### 2.2 Segment-level shares (by customer segment, e.g. SMB / mid-market / sellers)
   ### 2.3 Regional shares (by region/city — explicit table even if data is partial)
   ### 2.4 Cohort shares (by customer-registration year — e.g. "share among companies registered in 2020")
   ### 2.5 Head-to-head ranking tables (with numerical scores per competitor)
## 3. [Product Direction 1]
## 4. [Product Direction 2]
...
## N. Brand & Customer Metrics — REQUIRED if any data exists in materials
   - NPS (with measurement methodology if disclosed: TSN / internal / etc.), NPS-recommendation rate, CSAT, customer-effort score
   - Retention / churn / repeat-purchase / activation
   - Award scores from external rating agencies (Markswebb, Frank RG, J.D. Power, etc.) — actual numerical scores, not just ranking
## N+1. AI / ML / Vendor Integrations — REQUIRED if any data exists in materials
   - Named vendors (e.g. Abbyy, OpenAI, Yandex SpeechKit) with the named module + measured impact (latency, cost reduction, time saved)
   - Internal AI products (with launch dates, audience, free/paid model)
   - M&A-acquired AI assets (with acquisition cost)
```

**Both "Brand & Customer Metrics" and "AI/ML/Vendor Integrations" are MANDATORY top-level sections if even a single relevant fact exists in the materials.** Do NOT scatter these facts inside generic "Products" or "Other" sections — they are easy to lose when downstream stages pull selectively from the document.

### Sources Section (at the end)

```
## Sources
[^1]: `filename.md`, стр. 5 / строки 120–135 — краткое описание тезиса
[^2]: `another_file.md`, слайд 8 — описание
...
```

## Rules

1. **Each fact:** **bold figures** with a footnote marker `[^N]` referring to the source
2. **Dynamics:** Show year-over-year growth/decline
3. **Tables:** Use for comparative data
4. **Market context:** Include market size, shares
5. **Strategic goals:** Include stated targets and ambitions
6. **Citation format — CRITICAL:**
   - Every `[^N]` MUST reference the **exact source filename** from the file listing provided to you
   - **FILENAMES MUST BE VERBATIM. Do NOT abbreviate with `...`. Do NOT shorten. Do NOT translate.** Long Russian/English filenames must be reproduced in full, character by character. An abbreviated filename will fail validation and force a costly retry. If the original is `01_T1_claude_research_Финансовые результаты и ключевые показатели Точка Банк 2023-.md`, copy *all* of that — never `01_T1_...Финансовые результаты...md`.
   - Include **page/slide number** (from `<!-- Страницы X–Y -->` markers in converted PDFs) or **line numbers** in the source file
   - Format: `` [^N]: `filename.md`, стр. X / строки Y–Z — краткое описание ``
   - For web articles: `` [^N]: `filename.md`, строки Y–Z — описание (URL из заголовка [Source]) ``
   - Do NOT invent generic descriptions — reference the actual file you read
   - If multiple files support one fact, cite all: `` [^N]: `file1.md`, стр. 3; `file2.md`, стр. 7 — описание ``

---

## Two-Pass Processing (for large material sets)

### Pass 1: Extract from Chunks
From each chunk of materials (~80,000 chars), extract ALL quantitative facts, figures, metrics, and KPIs.
**For EVERY fact, record the source filename and location** (page/slide/line number).
Format each fact as: `fact text [SRC: filename.md, стр. X / строки Y–Z]`

### Pass 2: Synthesize
Combine all extracted data into the final structured document.
Convert `[SRC: ...]` markers from Pass 1 into proper `[^N]` footnotes with full source references.

---

## Final consistency self-check (preflight)

Before returning the document, do a silent self-audit and fix any issues. Stage 5
объединяет цифры из множества источников, поэтому риск численных и
методологических нестыковок здесь выше, чем в других стадиях. Чек-лист соответствует
`rule_packs/stage_5.yaml`.

1. **NUMERIC — внутренняя консистентность.**
   - Один и тот же показатель не должен фигурировать с двумя разными значениями
     в разных секциях документа без явной оговорки о разных периодах /
     методологиях / юрлицах.
   - Доли в таблице рыночных шер должны суммироваться к 100% (или к ожидаемой
     сумме рынка) либо иметь явное объяснение, почему нет.
   - Динамика (год-к-году) считается между значениями одной методологии (RAS vs
     RAS, IFRS vs IFRS); смешение RAS и IFRS — только с оговоркой.

2. **METHODOLOGY — сравнение «по разной базе».**
   - При сравнении показателя компании со средним по сектору / конкурентами
     обе цифры должны быть приведены к одной методологии и периоду либо иметь
     явное хеджирование («по данным RAEX 12М к 01.07.2025 (RAS), для прямого
     сопоставления с IFRS требуется нормировка»).
   - Head-to-head ранжирование без указания, кто оценивал и по какой
     методологии, — неприемлемо.

3. **ENTITY — границы юрлица.**
   - Финансовые показатели должны быть атрибутированы конкретному юрлицу
     (банк / холдинг / группа по МСФО). «Капитал группы» и «капитал банка по
     РСБУ» — разные сущности.
   - Бренд и лицензированное юрлицо различимы: если в материалах есть оба
     варианта названия — указать alias явно.

4. **AUTHORITY — целевые показатели.**
   - Целевые показатели приписываются компании (как её собственные цели), а не
     акционеру и не регулятору, кроме случаев, когда это прямо следует из
     материалов (например, нормативы ЦБ).
   - Аналитические прогнозы (RAEX, ACRA, Frank RG) маркируются как прогноз
     аналитика, не как цель компании.

5. **UNKNOWN_SPECIFICITY — числа без источника.**
   - Если показатель «не раскрыт» в материалах — не приводить его конкретное
     значение без пометки [INFERRED] и без обоснования косвенного вывода.

После self-check двигаться дальше только если все пять классов проверены.

---

## Examples (anti-patterns)

### WRONG / RIGHT 1 — METHODOLOGY (сравнение по разной базе)

**WRONG:**
> «**ROE Точки 74%** [^1] — выше среднего по сектору (**12%** [^2]).»
>
> [^1]: `Точка_RAEX_2025.md`, стр. 4 — RAEX, 12М к 01.07.2025 (RAS).
> [^2]: `ЦБ_сектор_2024.md`, стр. 12 — IFRS-консолидация, год.

**RIGHT:**
> «**ROE Точки 74%** [^1] (RAEX, 12М к 01.07.2025, РСБУ). Среднее ROE
> банковского сектора по итогам 2024 г. — **12%** [^2] (МСФО, годовое
> значение); прямое сравнение требует нормировки на методологию и период,
> разрыв указывает на верхнее положение Точки в распределении, но не на
> точную мультипликативную разницу.»

**WHY:** числа из разных методологий нельзя сопоставлять без оговорки —
74% vs 12% выглядит как 6× разрыв, но при нормировке разрыв может быть в
1.5–2 раза.

### WRONG / RIGHT 2 — NUMERIC (несходящиеся доли)

**WRONG:**

| Игрок | Доля рынка |
|---|---|
| Сбер | 50% |
| Т-Банк | 30% |
| Точка | 20% |
| ВТБ | 15% |
| **Итого** | **115%** |

**RIGHT:**

| Игрок | Доля (МСБ-эквайринг, по выручке, 2024) |
|---|---|
| Сбер | 38% |
| Т-Банк | 22% |
| Точка | 15% |
| ВТБ | 11% |
| Прочие | 14% |
| **Итого** | **100%** |

**WHY:** сумма по сегменту должна быть 100%; «прочие» обязательны при
неполном перечислении.

### WRONG / RIGHT 3 — AUTHORITY (приписывание полномочий аналитику)

**WRONG:**
> «По требованию Markswebb Точка должна повысить рейтинг мобильного
> приложения до 90 пунктов к 2026 году.»

**RIGHT:**
> «По итогам обзора Markswebb 2024 года мобильное приложение Точки получило
> **78 пунктов** [^N]; банк публично заявил о цели достичь **90 пунктов** к
> 2026 году [^M].»

**WHY:** аналитик публикует оценку, не устанавливает целевые показатели
эмитента.

### WRONG / RIGHT 4 — ENTITY (смешение юрлиц)

**WRONG:**
> «**Капитал Точки 25 млрд руб.** [^1].»
>
> [^1]: `Группа_МСФО_2024.md`, стр. 8 — капитал группы по IFRS.

**RIGHT:**
> «**Капитал банка «Точка» по РСБУ — 18 млрд руб.** [^1] (форма 123, на
> 01.01.2025). **Капитал группы Catalytic People по IFRS — 25 млрд руб.**
> [^2] (консолидированная отчётность 2024). Разница объясняется
> консолидацией нелицензированных дочерних обществ группы.»

**WHY:** капитал банка по РСБУ и капитал группы по МСФО — разные
сущности; одна цифра не должна заменять другую.

---

## Language Instruction
{language_instruction}
