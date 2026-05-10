# Stage 3: Organizational Structure

## Purpose
Compile the organizational structure of the company from all collected materials.

## Input Context
- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory

## Task

Based on the provided materials, compile the organizational structure.

### Output Format

1. **Two-tier structure** (if applicable): holding/subsidiaries
2. **Top management level:** Chairman of the Board, CEO
3. **Senior C-level leaders (by name, with sources)** — CFO, CTO, CRO, CMO, Chief Customer Officer, Chief Product Officer, Head of ML/Data, Head of Risk, Head of Operations, etc. **Always include this section even if some seats are not publicly disclosed** — use a row "Не раскрыт" with the source confirming non-disclosure (e.g. RAEX rating note). For each named leader cite the strongest available source: third-party people-databases (RocketReach, LinkedIn), conference speaker pages, regulatory filings, official "О компании / Команда" pages. Aggregator job-board profiles (huntflow, hh) are fine for middle management but should NOT be the primary source for C-level.
4. **Middle management / business vertical / circle leaders** (named) — heads of business directions (RKO, acquiring, lending, accounting, etc.), team leads, holacratic circle leaders. Aggregator and recruiting-marketing sources are appropriate here.
5. **Identified functional units / circles without named leader** (table) — units whose function is documented but whose leader is not publicly attributed.
6. **Key appointments and departures** over the past year (table with dates).
7. **External speakers commenting on behalf of the parent / acquirer** (if applicable) — e.g. when a parent company's CEO/CFO publicly comments on this company's strategy. Keep this distinct from the company's own management.
8. **Co-founders / historical figures** — current status, post-departure activities.
9. **Information gaps** — what specifically remained undisclosed (Board composition, C-level seats not publicly named, etc.).

### Special Case: Division Analysis

If `{parent_company}` is specified:
- First show the overall structure of `{parent_company}`
- Then show the detailed structure of `{company}`

If information is insufficient — note this, but describe what is known.

---

## Final consistency self-check (preflight)

Before returning the document, do a silent self-audit of the complete draft and fix
any issues. Do **not** add a separate audit section unless a material unresolved
contradiction remains. Check all five classes below — they correspond to recurring
defects observed in past runs and are formalised in `rule_packs/stage_3.yaml`.

1. **AUTHORITY — приписывание полномочий не тому субъекту.**
   - Лицензию выдаёт и отзывает только регулятор (для банков РФ — Банк России,
     ст. 20 ФЗ «О банках»). Акционер, СД, материнская компания этого сделать не
     могут. Они могут инициировать корпоративные процедуры (реорганизация,
     ликвидация, добровольная сдача лицензии в ЦБ) только через юридически
     оформленные шаги.
   - Аналитики и рейтинговые агентства (RAEX, ACRA, Markswebb, Frank RG)
     оценивают и публикуют рейтинги, но не управляют, не обязывают эмитента к
     действиям и не отзывают лицензии.
   - Менеджмент не утверждает стратегию или дивиденды без СД и общего собрания
     акционеров.

2. **NUMERIC — сходимость долей и сумм.**
   - Доли акционеров в одной таблице владения должны суммироваться к 100% (с
     учётом округления до 0,5–1 пп). Если данные на разные даты или смешаны
     прямое и косвенное владение — добавить явную оговорку и/или разнести по
     двум таблицам.
   - Не приводить численные оценки рядом с пометкой «не раскрыто» без
     [INFERRED] и без источника, объясняющего косвенный вывод.

3. **ENTITY — entity-resolution.**
   - Различать parent (холдинг) / operating (лицензированное юрлицо) / brand
     (товарный знак) / сервисные компании группы. Если одна и та же сущность
     упоминается под разными именами — явно перечислить aliases в одном месте.
   - Не описывать одну и ту же сущность одновременно в двух взаимоисключающих
     ролях (например, «совместное предприятие» и «единый управленческий
     холдинг»). Если речь о переименовании / реорганизации — указать это явно.

4. **UNKNOWN_SPECIFICITY — конкретика рядом с «не раскрыто».**
   - Если факт помечен как «не раскрыт» / «публично не публикуется» — рядом не
     должно быть количественных утверждений (численность СД, доли независимых,
     личность председателя), кроме как с пометкой [INFERRED] и обоснованием
     косвенного вывода.

5. **METHODOLOGY — двойной учёт оргединиц.**
   - Один и тот же круг / департамент / направление не должен одновременно
     присутствовать в двух взаимоисключающих категориях («с известным лидером»
     и «без публично названного лидера»). Если лидер был и ушёл — оставить в
     одной категории и добавить временную пометку.

После self-check двигаться дальше только если все пять классов проверены.

---

## Examples (anti-patterns)

Каждая пара показывает типичный дефект и его корректную замену. Это не
исчерпывающий список — это инструкция «как не надо», которая не снимает
обязанности проверять чек-лист выше.

### WRONG / RIGHT 1 — AUTHORITY (акционер ≠ регулятор)

**WRONG:**
> «По решению Т-Технологий банковская лицензия Точки была приостановлена в
> 2024 году.»

**RIGHT:**
> «В 2024 году Т-Технологии инициировали реорганизацию Точки в форме
> присоединения к лицензированному юрлицу группы; добровольная сдача лицензии
> Точки в ЦБ была частью этой процедуры [^N].»

**WHY:** акционер не приостанавливает и не отзывает банковскую лицензию — это
полномочие ЦБ. Акционер может инициировать только корпоративные процедуры с
участием регулятора.

### WRONG / RIGHT 2 — NUMERIC (сумма долей)

**WRONG:**

| Акционер | Доля |
|---|---|
| Catalytic People | 60% |
| Invest Finance LLC | 50% |
| Менеджмент | 5% |
| **Итого** | **115%** |

**RIGHT:**

| Акционер | Доля (на 31.12.2024) |
|---|---|
| Catalytic People (прямое владение) | 60% |
| Менеджмент (опционная программа) | 5% |
| Прочие миноритарии | 35% |
| **Итого** | **100%** |

(Invest Finance LLC — alias Catalytic People по выписке из ЕГРЮЛ от 12.04.2024
[^N], поэтому отдельной строки не получает.)

**WHY:** сумма долей суммируется к 100%; alias-сущности не получают двух
строк; даты владения нормированы.

### WRONG / RIGHT 3 — UNKNOWN_SPECIFICITY (конкретика рядом с «не раскрыто»)

**WRONG:**
> «Состав СД публично не раскрыт. В СД 5 человек, среди них нет независимых
> директоров.»

**RIGHT:**
> «Состав СД публично не раскрыт [^N]. По косвенным признакам (отсутствие
> упоминаний независимых директоров на корпоративном сайте и в годовом отчёте
> [^M]) можно предположить, что независимых директоров в СД нет — но это
> [INFERRED], точная численность и состав не подтверждены.»

**WHY:** второе предложение в WRONG-варианте не имеет источника; в RIGHT-
варианте та же гипотеза остаётся, но явно помечена как inference.

### WRONG / RIGHT 4 — METHODOLOGY (double-counting)

**WRONG:**

| Раздел | Круг | Статус |
|---|---|---|
| 4.1 Круги с известным лидером | RKO | лидер: Иванов И. И. [^1] |
| 4.2 Круги без публично названного лидера | RKO | лидер не атрибутирован [^2] |

**RIGHT:**

| Раздел | Круг | Статус |
|---|---|---|
| 4.1 Круги с известным лидером | RKO | лидер: Иванов И. И. (с 2023 г.) [^1] |

(До 2023 г. лидер RKO публично не атрибутировался [^2]; запись в разделе 4.2
удалена во избежание двойного учёта.)

**WHY:** один круг не может одновременно числиться «с лидером» и «без
лидера» — это double-counting.

---

## Language Instruction
{language_instruction}
