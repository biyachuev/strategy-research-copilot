# Stage 1: Scan and Generate Search Queries

## Purpose
Analyze existing materials in the working directory and generate research directions for web search.

## Input Context
- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Existing materials summary: `{summaries}`

## Task

Mode instruction: {search_mode_instruction}

Jurisdiction (resolved upstream): **{jurisdiction}** — the source list below has been pre-filtered to this jurisdiction. Do not generate queries against the other jurisdiction's domains.

---

### For Claude WebSearch mode (`--search-engine claude`)

Generate **13-16 research themes** for in-depth web search (covering items 1-13 below as mandatory + 0-3 from the optional list when relevant). Each theme is a research direction to find maximum relevant information; do NOT compress two distinct mandatory items into one theme.

**Required (universal — narrative / analyst-style sources):**
1. Financial results and KPIs (revenue, profit, growth, investments)
2. Strategy, vision, and development plans
3. Organizational structure and key executives — **including senior C-level leaders by name** (CEO/CFO/CTO/CRO/CMO/Chief Customer Officer/Head of ML/etc.). Do NOT rely only on aggregator job-board profiles for senior management — explicitly query third-party people-databases (`site:rocketreach.co`, `site:linkedin.com/in/`, conference speaker pages, panel rosters) to get **named** leaders beyond the CEO. If holacratic/non-classical org → still extract named circle leaders.
4. **Products, technologies, and market position** — including:
   - **Concrete AI/ML vendor implementations** with named vendor + measured impact (e.g., "Abbyy for ticket auto-routing, target −15% handling time"). Don't accept generic "we use AI" claims — push for named vendors, named modules, named effects.
   - **Brand & customer metrics:** NPS, NPS-recommendation, CSAT, customer-effort score, retention, churn, repeat-purchase rate, public award scores (Markswebb, Frank RG, J.D. Power, etc.) **with the actual numerical scores**, not just "ranked top-3".
   - **Internal product names** (e.g., "Точка Финлид", "24AI", "MPSTATS") with launch dates, investment amounts, and acquisition details.
5. **Competitors and market context** — including:
   - **Segment-level, regional, and cohort-level market shares.** Not just national share; ask for: share by customer-cohort year (e.g., "share among companies registered in 2020"), share by region/city (e.g., "share in Chelyabinsk"), share by segment (e.g., "share among marketplace sellers"). These hyper-specific shares are often where a company's real strength lives — the national average masks them.
   - **Direct head-to-head ranking tables** with actual numerical scores per competitor (not "we are #1" but "Bank A 94.2 / Bank B 91.4 / us 74.9").

**Required (universal — primary sources, reveal real capabilities and management systems beyond press positioning):**
6. **Job openings and team structure** — read **individual vacancy pages** on the company's own careers site (patterns: `careers.<domain>`, `jobs.<domain>`, `hr.<domain>`, `<domain>/careers/`), not just an aggregator. Vacancy descriptions reveal which teams are actually being built and what stack/processes are used.
7. **Official product, tariff, and pricing pages — including sub-vertical pages** — segment-specific landing pages (`<domain>/<segment>/`, `<domain>/pricing/<segment>/`, `<domain>/big-business/`, `<domain>/enterprise/`) **and especially the deeper sub-vertical pages within product lines**: `<domain>/<product_line>/<sub_vertical>/` (e.g. `/rko/payments-china/`, `/rko/ved-china/`, `/payments/turkey/`). Sub-vertical pages contain concrete tariffs, fees, and conditions that reveal the real Where-to-Play structure with hard numbers.
8. **Mission / values / promises pages** — `<domain>/mission/`, `<domain>/values/`, `<domain>/about/`, `<domain>/our-purpose/`, `<domain>/promises/`. Strongest source for Winning Aspiration and How to Win positioning.
9. **Company's own newsroom / press releases** — `<domain>/news/`, `<domain>/press/`. More authoritative than secondary press for product launches, deals, awards.
10. **Knowledge base / help / blog on company's own site** — `<domain>/knowledge/`, `<domain>/help/`, `<domain>/blog/`, `<domain>/journal/`, `<domain>/learn/`. What the company *tells customers* — soft proxy for real product strategy and target segments. Often diverges from marketing-speak in interesting ways.
11. **Wikipedia article** (if it exists) — `ru.wikipedia.org/wiki/<company>` and/or `en.wikipedia.org/wiki/<company>`. Curated baseline for history, ownership changes, key dates, controversies, and the basic factual scaffolding that other sources assume you already know.
12. **Structural / corporate disclosure pages on company's own site** — `<domain>/disclosure/`, `<domain>/bank-holding/`, `<domain>/group-structure/`, `<domain>/shareholders/`, `<domain>/about/structure/`. Where regulatory or governance disclosures live: subsidiary list, ownership chain, banking-group composition, board, charter. Distinct from mission pages — these are formal/legal, not marketing.

{claude_jurisdiction_block}

**Required (universal — disconfirming / critical evidence). DO NOT SKIP. The pipeline is otherwise biased toward confirming the company's positioning:**
13. **Counter-signals against the company's narrative** — actively look for evidence that contradicts the claimed strategy or strengths. Examples:
    - Missed targets vs prior public guidance; downgrades; covenant breaches.
    - Customer churn / NPS issues / negative reviews on segment-specific platforms.
    - Lawsuits, regulatory actions, fines, sanctions, settlements.
    - Senior executive departures (especially clusters), reorgs that walk back prior strategy.
    - Layoffs, hiring freezes, office closures, product deprecations.
    - Competitor wins on the company's *claimed* strongholds (deals, accounts, hires lost).
    - Analyst downgrades, short-seller reports, accounting concerns.
    - Stated goals from N–2 / N–1 years that quietly disappeared from current communication.

  These themes are essential for honest confidence scoring later. If a company genuinely has no disconfirming signal in public, the search will return little — that's information too. Do not omit the theme just because you expect it to be sparse.

**Optional (universal, if relevant):**
- Management interviews and public statements
- Recent news, appointments, deals
- M&A history with deal sizes

**Output format:** JSON array of strings
```json
[
  "Financial results and investments of company X in 2024-2025",
  "Strategy of X: plans and priorities",
  "Individual vacancy descriptions on careers site of X (hr.<domain>, careers.<domain>)",
  "Mission, values, and promises pages on official site of X",
  "Disconfirming evidence on X: missed targets, lawsuits, executive departures, layoffs, customer complaints, abandoned strategic goals",
  ...
]
```

---

### For DuckDuckGo mode (`--search-engine ddg`)

Generate **22-35 specific search queries** in both Russian and English (or English only for international companies). The mandatory universal items below (13), plus the jurisdiction block (4-9 items), plus the disconfirming-evidence block (6 universal + 4 Russian-localised when applicable) sum to ~23-32 queries before any optional refinements; aim for the upper end if the company is multi-segment.

**Universal (always include):**
1. Annual reports and financial results
2. Investor presentations
3. Management interviews and quotes (CEO, VP, directors)
4. Analytical articles about the company and its strategy — **plus explicit AI/ML vendor implementations** (`"{company}" Abbyy OR OpenAI OR Yandex SpeechKit OR ML use case`); **plus brand/customer metrics** (`"{company}" NPS`, `"{company}" CSAT`, `"{company}" Markswebb баллы`, `"{company}" Frank RG`).
5. Organizational structure and key appointments — **including senior named leaders beyond CEO**: `site:rocketreach.co "{company}"`, `site:linkedin.com/in/ "{company}" CFO OR CTO OR CRO OR CMO OR "Head of"`, conference speaker pages.
6. Market context and competitors — **plus segment-/region-/cohort-level shares**: `"{company}" доля рынка по регионам`, `"{company}" доля среди компаний регистрации <year>`, `"{company}" share by region OR by cohort OR by segment`; **plus head-to-head ranking tables** with numerical scores.
7. **Vacancies on company's own careers site** — `site:careers.<domain>`, `site:jobs.<domain>`, `site:hr.<domain>`
8. **Official product / tariff pages — including sub-vertical pages** — `site:<official_domain> тарифы OR pricing`, segment landing pages, AND deeper sub-vertical pages: `site:<official_domain>/<product_line>/`, e.g. `site:<official_domain>/rko/` to find sub-vertical product pages
9. **Mission / values pages** — `site:<official_domain> mission OR mission OR ценности OR values`
10. **Company's own newsroom** — `site:<official_domain>/news/ "{company}"`
11. **Knowledge base / help / blog on company's site** — `site:<official_domain>/knowledge/`, `site:<official_domain>/help/`, `site:<official_domain>/blog/`
12. **Wikipedia** — `site:ru.wikipedia.org "{company}"` and/or `site:en.wikipedia.org "{company}"`
13. **Structural / corporate disclosure pages** — `site:<official_domain>/disclosure/`, `site:<official_domain>/bank-holding/`, `site:<official_domain>/group-structure/`, `site:<official_domain>/shareholders/`

{ddg_jurisdiction_block}

**Disconfirming evidence (universal — always include; jurisdiction-specific localised counterparts are already in the jurisdiction block above):**
- `"{company}" lawsuit OR settlement OR fine OR investigation`
- `"{company}" missed guidance OR downgrade OR covenant`
- `"{company}" executive departure OR resigned OR step down`
- `"{company}" layoffs OR job cuts OR hiring freeze OR reorganization`
- `"{company}" customer complaint OR churn OR negative review`
- `"{company}" loses deal OR loses contract` and `"competitor" beats "{company}"`

**Output format:** JSON array of strings
```json
[
  "query 1",
  "query 2",
  ...
]
```

---

## Language Instruction
{language_instruction}
