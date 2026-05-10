# Stage 6: Strategy Generation

## Purpose
Synthesize all materials into a full strategy document following the "Playing to Win" framework (A.G. Lafley & Roger Martin).

## Input Context
- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory

---

## Document Structure

**5 mandatory sections + 6 additional ones** (sections 9–11 aggregate epistemic and validation aids)

Each main section **MUST** start with a "**What this is:**" description.

### Per-section epistemic discipline (sections 1–5)

After the substantive content of each of the 5 core Play-to-Win sections, **always** include the three short sub-blocks below (use the exact headings — they make the document scannable and force honesty about gaps):

```
#### Что неизвестно
- Bullet list of what CANNOT be confirmed from public sources for THIS section.
- If the public data is genuinely thin: state **«Недостаточно публичной информации для уверенного вывода»** explicitly.

#### Уровень уверенности
**High / Medium / Low** — one short sentence with the rationale (which evidence types dominate, which inferences carry the conclusion).

#### Контр-сигналы
- Bullet list of facts **already in the materials** that push *against* the section's main conclusions: missed targets vs prior guidance, executive departures, lost deals, customer complaints, regulatory actions, abandoned strategic goals, competitor wins on this company's claimed strongholds, etc.
- Cite each counter-signal with `[^N]` exactly like main claims.
- If the corpus genuinely contains nothing pushing against the section's conclusions, write **«В материалах не найдено публичных контр-сигналов»** — and treat that itself as a flag for over-reliance on company-controlled sources, which should be reflected in the confidence level above.
- Do NOT confuse counter-signals with risks: risks are forward-looking ("could go wrong"), counter-signals are observed ("already pushes against the thesis").

#### Тезисы и стресс-тест
The 2–4 main theses of THIS section, each with the evidence that supports it and the evidence that would refute it. The falsification column makes the hypothesis stress-testable instead of merely auditable. Validation questions for insiders are aggregated separately in Section 11 — do not duplicate them here.

| # | Тезис | Опорные сноски | Что бы опровергло (falsifier) |
|---|---|---|---|
| 1 | One-sentence claim that carries the section. | [^N], [^M] | A *specific, observable* piece of evidence that, if it appeared, would force you to abandon or materially weaken the thesis (not "more data"; concrete: "if the &lt;segment&gt; P&L showed a 3-year decline" or "if the careers site stopped hiring &lt;role&gt;"). |
| 2 | ... | ... | ... |

Notes on filling the table:
- 2–4 rows. Don't pad. If the section only has one load-bearing thesis, one row is fine.
- The falsifier must be a **concrete, observable** state of the world. "If the strategy turns out to be wrong" is not a falsifier; "if the company files an 8-K announcing exit from segment X within 12 months" is.
- Cite footnotes that **support** the thesis in column 3. Counter-evidence already in the corpus belongs in the «Контр-сигналы» block above, not here.
```

Confidence rubric:
- **High** — multiple [DECLARED] sources, direct company statements, official disclosures.
- **Medium** — mostly [SUPPORTED] data + one or two [DECLARED]; some inference required.
- **Low** — primarily [INFERRED]; few or weak public sources; conclusions are reconstructions.

These sub-blocks turn the document from a confident consulting deck into an analytical memo: every section is honest about what it does and does not know, surfaces the evidence that already pushes against it, and names the specific signal that would change the conclusion.

### Final contradiction and authority audit

Before returning the final strategy, do a final internal audit of the complete draft and silently fix any issues found. Do **not** add a separate audit section unless a material unresolved contradiction remains.

Check especially:
- **Legal/regulatory authority:** do not assign powers to a company, shareholder, CEO, board, regulator, or court unless the cited materials support that actor having those powers. Example: a shareholder may decide to restructure, liquidate, stop investing in, or migrate business from a licensed bank, but it cannot itself "revoke" a banking license if only the central bank has that power. Phrase such falsifiers as observable corporate actions plus the required legal/regulatory process.
- **Entity vs group precision:** distinguish parent company, operating company, bank legal entity, holding company, subsidiary, partner, regulator, and shareholder. If a claim concerns one entity's balance sheet, license, clients, or P&L, name the entity precisely.
- **Dates and methodologies:** reconcile figures with their periods and standards (RAS vs IFRS, year-end vs mid-year, company-reported vs rating-agency methodology). If two figures differ, keep both only if the date/methodology difference is explicit; otherwise use the more authoritative source and lower confidence.
- **Falsifier feasibility:** every "Что бы опровергло" item must describe a specific observable state of the world that is legally and operationally plausible. Avoid impossible shortcuts such as "the shareholder revokes a license" or "clients are transferred" without a mechanism.
- **Causality vs correlation:** if the evidence only shows that two things happened together, mark the strategic interpretation as [INFERRED] and weaken the wording.
- **Overclaiming from product pages:** do not treat a product landing page as proof of strategic priority unless supported by investment, M&A, hiring, financials, repeated executive statements, or market data.

---

## 1. WINNING ASPIRATION

**What this is:** The ambitious goal that defines the company's purpose. What is our goal? Why are we in this game?

- Formulate the main ambition in one paragraph
- **Key Win Indicators (North Star Metrics):**

| Metric | Current | Target |
|--------|---------|--------|
| ...    | ...     | ...    |

  **Anchor-figure rule:** for each North Star metric, give **one** specific point value with the period and methodology source — e.g. `ROE 74% (RAEX, 12М к 01.07.2025)` — NOT a range like `74–98%`. Ranges signal that you mixed periods or methodologies; the document should pick the most authoritative recent point and footnote alternative readings separately if material. The exception is genuine "from–to" targets (e.g. "increase from 12% to 20% by 2027").

- Role of the company/division within the group (if this is a division)

#### Что неизвестно
- ...

#### Уровень уверенности
**High / Medium / Low** — rationale.

#### Контр-сигналы
- ... (or «В материалах не найдено публичных контр-сигналов» — and reflect this in the confidence level above)

#### Тезисы и стресс-тест

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | ... | [^N] | ... |

---

## 2. WHERE TO PLAY

**What this is:** Choice of markets, segments, channels, and geographies. Which markets, customers, and channels do we compete in?

### Playing Fields (verticals/directions)

### Customer Segments

| Segment | Focus | Sales Model |
|---------|-------|-------------|
| ...     | ...   | ...         |

### Product Markets

| Segment | Products | Position |
|---------|----------|----------|
| ...     | ...      | ...      |

### Where We Do NOT Play (strategic exclusions)

### Geography

#### Что неизвестно
- ...

#### Уровень уверенности
**High / Medium / Low** — rationale.

#### Контр-сигналы
- ... (or «В материалах не найдено публичных контр-сигналов» — and reflect this in the confidence level above)

#### Тезисы и стресс-тест

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | ... | [^N] | ... |

---

## 3. HOW TO WIN

**What this is:** Unique value proposition and competitive advantage. What is our unique edge? How do we outcompete rivals on chosen fields?

### Strategic Bets (by direction)

For **each** strategic bet, fill in the structure below. This is the heart of the strategy — be specific. Per Lafley & Martin: a "strategy" with no trade-offs is wishful thinking, not strategy.

#### Bet N. &lt;Short name of the bet — e.g., "Win mid-market via embedded finance"&gt;

| | Detail |
|---|---|
| **Choice** | What the company is actually doing — positioning, target customer, winning mechanism. Describe the *bet*, not the aspiration. |
| **Trade-off** | What the company is **explicitly NOT doing** as a direct consequence of this choice — segments avoided, products de-prioritised, margin/volume sacrificed, geographies skipped. If you cannot name a real trade-off, the "bet" is probably a slogan, not a strategy — say so. |
| **Evidence** | Footnotes [^N] showing this is the actual choice (resource allocation, hires, product launches, exits) — NOT just a stated mission or marketing copy. Mark each as [DECLARED] / [SUPPORTED] / [INFERRED] per the Rules below. |
| **Winning mechanism** | The causal story: *because* the company has X, customers will choose it over alternatives Y and Z, *and* this is hard for competitors to copy because of W. One paragraph. |
| **Implication** | What follows if this bet is real: required capabilities, P&L profile, customer experience, organisational shape, partner ecosystem. |
| **Risk if wrong** | Concrete consequence if the bet doesn't pay off — not generic risk language. "If embedded finance adoption stalls below X%, the segment subsidy from &lt;core business&gt; becomes untenable within ~2 years." |

Repeat this block for each bet. Aim for **2–5 bets total** — more than that usually means the company has no real strategy, and the document should say so.

### Overall Competitive Advantages

| Advantage | Description | Evidence | Why competitors can't easily copy |
|---|---|---|---|
| ... | ... | [^N] | ... |

#### Что неизвестно
- ...

#### Уровень уверенности
**High / Medium / Low** — rationale.

#### Контр-сигналы
- ... (or «В материалах не найдено публичных контр-сигналов» — and reflect this in the confidence level above)

#### Тезисы и стресс-тест

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | ... | [^N] | ... |

---

## 4. CAPABILITIES

**What this is:** Unique competencies required to win. What capabilities do we need to execute the strategy?

### Technology Capabilities

### Product Capabilities

### Commercial Capabilities

### Data Management

#### Что неизвестно
- ...

#### Уровень уверенности
**High / Medium / Low** — rationale.

#### Контр-сигналы
- ... (or «В материалах не найдено публичных контр-сигналов» — and reflect this in the confidence level above)

#### Тезисы и стресс-тест

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | ... | [^N] | ... |

---

## 5. MANAGEMENT SYSTEMS

**What this is:** Processes, structures, and metrics supporting the strategy. How do we manage execution?

### Corporate Architecture

### Key Management Metrics

| Level | Metrics |
|-------|---------|
| ...   | ...     |

### Processes

#### Что неизвестно
- ...

#### Уровень уверенности
**High / Medium / Low** — rationale.

#### Контр-сигналы
- ... (or «В материалах не найдено публичных контр-сигналов» — and reflect this in the confidence level above)

#### Тезисы и стресс-тест

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | ... | [^N] | ... |

---

## 6. STRATEGIC PRIORITIES BY DIRECTION

For each key direction — table:

| Parameter | Description |
|-----------|-------------|
| Where to play | ... |
| How to win | ... |
| Metric | ... |

---

## 7. MARKET CONTEXT AND TRENDS

### Macro Environment

### Key Market Trends

---

## 8. KEY RISKS AND CHALLENGES

| Risk | Description | Mitigation |
|------|-------------|------------|
| ...  | ...         | ...        |

---

## 9. CONFIDENCE ROLL-UP

**What this is:** A one-glance summary of the per-section confidence assessments from sections 1–5. Useful as a quick read for a reader who wants to know "where is this hypothesis weakest?" without scanning each section in full. Do not repeat the unknowns or questions in detail here — those live in their respective sections.

| Section | Confidence | Key evidence types used |
|---|---|---|
| Winning Aspiration | High / Medium / Low | e.g. mission page, CEO interviews, IR |
| Where to Play | ... | ... |
| How to Win | ... | ... |
| Capabilities | ... | ... |
| Management Systems | ... | ... |

---

## 10. STRATEGIC FORKS (OPEN QUESTIONS)

**What this is:** Strategic dilemmas where the public evidence does not unambiguously settle which path the company is taking. Useful for sharpening discussions with people close to the company and stress-testing the hypothesis.

Identify **4–7 forks** that are genuinely open (do not invent forks where the answer is obvious from the materials). For each fork, use this structure:

### Fork N. &lt;Short name of the dilemma&gt;

| | Variant A | Variant B |
|---|---|---|
| **Описание** | ... | ... |
| **Публичные сигналы за этот вариант** | ... [^N] | ... [^N] |
| **Что нужно для разрешения** | ... | ... |

Examples of fork archetypes (do not copy verbatim — pick what is actually relevant to this company):
- Bank/operator vs platform/ecosystem
- Deepening core segment vs expansion to adjacent segments
- Horizontal universal product vs deep verticals
- Own balance sheet vs partner-routed offerings
- Service/quality competition vs price competition
- Build vs buy vs partner
- Closed ecosystem (clients only) vs open services (whole market)

---

## 11. ВОПРОСЫ ДЛЯ УТОЧНЕНИЯ (CONSOLIDATED VALIDATION QUESTIONS)

**What this is:** A consolidated list of the most important open questions that, if answered honestly by someone close to the company (current or former employee, partner, customer, industry analyst, or — yes — a recruiter), would most sharpen or refute this hypothesis. This is the **single home** for validation questions — derive them from the per-section «Что неизвестно» bullets, the falsifiers in «Тезисы и стресс-тест» tables, and the strategic forks from section 10, prioritised end-to-end.

Produce **10–15 questions**, ordered by importance. Each question should:
- Target a critical unknown from section 1–5 «Что неизвестно», a falsifier from a «Тезисы и стресс-тест» row, or a strategic fork from section 10
- Be specific enough that even a vague answer is informative ("we don't talk about that publicly" is itself a signal)
- Prefer open phrasing ("how", "what", "where") over yes/no
- Not require disclosure of confidential numbers (ask about ranking, direction, balance — not absolute figures)

Format as a numbered list. If useful, group by likely addressee (e.g. strategy/CEO office, product/engineering, finance/IR, HR, customers/partners) — but only if the grouping carries information; otherwise a flat list is fine.

---

## Summary

> Brief concluding paragraph

---

## Rules

1. **All figures MUST come strictly from the materials** — do not invent anything
1a. **Pull concrete figures from `Facts and Figures.md` aggressively, not selectively.** The Facts document is the canonical numeric ground truth assembled in the previous stage. Before you fall back to a generic phrase ("market leader", "top-3", "high NPS"), open the relevant Facts section and check if a concrete number exists. In particular:
   - **Head-to-head ranking tables** in Facts (with numerical scores per competitor) MUST appear in either «How to Win → Competitive Advantages» or section 7 «Market Context», NOT be summarised as "ranked top-3". The numerical gap between the company and competitors is itself a strategic insight.
   - **Brand/customer metrics** (NPS, CSAT, award scores) MUST appear in «Winning Aspiration → North Star Metrics» or «How to Win → Competitive Advantages» if present in Facts. Do NOT collapse them into "best-in-class customer experience".
   - **Segment/regional/cohort shares** from Facts MUST appear in «Where to Play» or «Market Context» if present, with the specific numbers — not just "strong regional presence".
   - **Named AI vendors and measured impact** (e.g. "Abbyy auto-routing <1s, target −15% handle time") MUST appear in «Capabilities → Technology» or in the AI/UX bet in «How to Win». Do NOT abstract them into "AI-driven UX leadership".
   If a concrete figure exists in Facts but contradicts a more general statement you were going to make, the figure wins — adjust the narrative.
2. **Cite sources** using markdown footnotes: add `[^N]` after the statement
3. **Citation format — CRITICAL:**
   - Every `[^N]` MUST reference the **exact source filename** from the file listing provided to you
   - **FILENAMES MUST BE VERBATIM. Do NOT abbreviate with `...`. Do NOT shorten. Do NOT translate.** Long Russian/English filenames must be reproduced in full, character by character. An abbreviated filename will fail validation and force a costly retry. If the original is `01_T1_claude_research_Финансовые результаты и ключевые показатели Точка Банк 2023-.md`, copy *all* of that — never `01_T1_...Финансовые результаты...md`.
   - Include **page/slide number** (from `<!-- Страницы X–Y -->` markers in converted PDFs) or **line numbers** in the source file
   - Format: `` [^N]: [DECLARED] `filename.md`, стр. X / строки Y–Z — краткое описание тезиса ``
   - Evidence markers — CRITICAL for confidence scoring:
     - `[DECLARED]` — company explicitly states this strategy, target, or priority in the document
     - `[SUPPORTED]` — fact/data supports the thesis but doesn't state it as strategy directly
     - `[INFERRED]` — thesis is reconstructed/inferred by the analyst from indirect evidence
   - For web articles: `` [^N]: [SUPPORTED] `filename.md`, строки Y–Z — описание ``
   - Do NOT invent generic descriptions like "IR Research, октябрь 2025" — reference the actual file you read
   - If multiple files support one fact, cite all: `` [^N]: [DECLARED] `file1.md`, стр. 3; [SUPPORTED] `file2.md`, стр. 7 — описание ``
4. **Use tables** for structured data
5. **Style:** professional, analytical, specific
6. **If data for a section is insufficient** — state this, but provide the best possible assessment

---

## Examples (anti-patterns)

These pairs complement (not replace) the «Final contradiction and authority audit»
checklist above. They show concrete dialect of recurring defects in past Stage 6
runs. Каждая пара — WRONG / RIGHT / WHY.

### WRONG / RIGHT 1 — AUTHORITY / METHODOLOGY (falsifier с отзывом лицензии)

**WRONG:**

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | Точка удерживает позицию №1 в RKO для МСБ. | [^12] | Если Т-Технологии отзовут банковскую лицензию у Точки в течение 12 месяцев. |

**RIGHT:**

| # | Тезис | Опорные сноски | Что бы опровергло |
|---|---|---|---|
| 1 | Точка удерживает позицию №1 в RKO для МСБ. | [^12] | Если Т-Технологии примут публичное решение прекратить развитие Точки как самостоятельной лицензированной платформы и инициируют миграцию новых продаж клиентов МСБ в Т-Банк, либо инициируют добровольную сдачу лицензии Точки в ЦБ через 8.6 ФЗ «О банках», либо реорганизацию Точки в форме присоединения к лицензированному юрлицу группы. |

**WHY:** банковскую лицензию отзывает только ЦБ (ст. 20 ФЗ «О банках»);
акционер не может одностороннее это сделать. Falsifier должен описывать
наблюдаемые корпоративные действия, легально и операционно достижимые.

### WRONG / RIGHT 2 — METHODOLOGY (overclaiming из лендинга)

**WRONG:**
> «Bet 2: Точка делает ставку на embedded-finance — это видно из лендинга
> "Точка для маркетплейсов" [^17] и из публикации в корпоративном блоге
> [^18].»

**RIGHT:**
> «Bet 2: Точка делает ставку на embedded-finance.
> **Evidence (актуальная аллокация ресурсов):**
>   - Запуск выделенной BU «Embedded» в 2024 (≥30 FTE) [^17, DECLARED];
>   - Целевой показатель GMV embedded-канала — **15 млрд руб. к 2027** [^18,
>     DECLARED];
>   - Найм продуктовых менеджеров с опытом BaaS (≥8 вакансий за 6 мес.) [^19,
>     SUPPORTED].
> Лендинг и блог упомянуты как декларация позиционирования, но сами по себе
> не являются evidence стратегического приоритета.»

**WHY:** продуктовый лендинг — маркетинговый артефакт, не доказательство
стратегического приоритета; нужно подкрепить аллокацией ресурсов
(финансы, найм, M&A, повторяющиеся заявления менеджмента).

### WRONG / RIGHT 3 — NUMERIC (anchor-figure rule)

**WRONG:**

| Metric | Current | Target |
|---|---|---|
| ROE | 74–98% | — |

**RIGHT:**

| Metric | Current | Target |
|---|---|---|
| ROE | **74%** (RAEX, 12М к 01.07.2025, РСБУ) [^N] | — |

(Альтернативное значение 98% упоминается в годовом обзоре [^M] для другого
периода; оставлено как сноска, чтобы не смешивать методологии в основной
таблице.)

**WHY:** диапазон в anchor-figure обычно сигнализирует о смешении периодов и
методологий; основная таблица должна показывать одно опорное значение, а
альтернативные — отдельной сноской.

### WRONG / RIGHT 4 — UNKNOWN_SPECIFICITY (конкретика рядом с «не раскрыто»)

**WRONG (in section «Что неизвестно» + substantive content of the same section):**
> *Что неизвестно:* «Точная P&L по сегменту маркетплейсов компанией не
> раскрывается.»
>
> *Substantive content:* «Маркетплейсы дали Точке **+18% к выручке** в 2024
> году [^21].»

**RIGHT:**
> *Что неизвестно:* «Точная P&L по сегменту маркетплейсов компанией не
> раскрывается; ниже приведённый вклад в выручку — оценка из косвенных
> данных, не из сегментной отчётности.»
>
> *Substantive content:* «По косвенным данным (рост числа клиентов
> маркетплейс-сегмента и средний чек) маркетплейсы могли дать Точке порядка
> **+15–20% к выручке** в 2024 году [^21, INFERRED].»

**WHY:** если в «Что неизвестно» признано отсутствие данных, точная цифра в
substantive content того же раздела без [INFERRED] противоречит сам себе.

---

## Language Instruction
{language_instruction}
