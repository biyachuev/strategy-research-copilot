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

## Language Instruction
{language_instruction}
