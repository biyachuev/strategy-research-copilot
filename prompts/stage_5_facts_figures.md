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

## Language Instruction
{language_instruction}
