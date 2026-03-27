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

### For Claude WebSearch mode (`--search-engine claude`)

Generate **5-7 research themes** for in-depth web search. Each theme is a research direction to find maximum relevant information.

**Required directions:**
1. Financial results and KPIs (revenue, profit, growth, investments)
2. Strategy, vision, and development plans
3. Organizational structure and key executives
4. Products, technologies, and market position
5. Competitors and market context

**Optional (if relevant):**
6. Management interviews and public statements
7. Recent news, appointments, deals

**Output format:** JSON array of strings
```json
[
  "Financial results and investments of company X in 2024-2025",
  "Strategy of X: plans and priorities",
  "Organizational structure and key executives of X",
  ...
]
```

---

### For DuckDuckGo mode (`--search-engine ddg`)

Generate **10-15 specific search queries** in both Russian and English.

**I need to find:**
1. Annual reports and financial results
2. Investor presentations
3. Management interviews and quotes (CEO, VP, directors)
4. Analytical articles about the company and its strategy
5. Organizational structure and key appointments
6. Market context and competitors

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
