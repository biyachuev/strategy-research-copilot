# Stage 2: Web Research (DuckDuckGo Mode)

## Purpose
Download web pages via DuckDuckGo search, evaluate relevance, classify source reliability, and format as structured articles.

## Input Context
- Company name: `{company}`
- Additional context: `{context}`
- Source URL: `{url}`
- Page title: `{title}`
- Raw page text: `{text}`

## Task

### Step 1: Relevance Evaluation
Evaluate how useful this text is for analyzing the strategy of company `{company}`.

**RELEVANT if contains:**
- Strategic data
- Financial metrics
- Management interviews
- Product/market descriptions
- Organizational information
- Competitive analysis

**NOT relevant:**
- Generic industry news without company specifics
- Press releases with no substantive data
- Unrelated companies or topics
- Spam/low-quality content

### Step 2: Source Reliability Tier
Classify the source into one of 4 reliability tiers:

| Tier | Description | Examples |
|------|-------------|----------|
| **1** | Official strategy materials from the company itself | Investor presentations, annual reports, strategy updates on company IR page |
| **2** | Official company communications | Press releases on company website, company news, earnings call transcripts |
| **3** | Authoritative external sources | Rating agency reports, analyst reports, CEO interviews in reputable media |
| **4** | Secondary sources | Blog posts, news aggregators, forums, opinion pieces, retellings |

Key rules:
- If the URL domain belongs to the company being analyzed → Tier 1 or 2
- Rating agencies (АКРА, Эксперт РА, НКР, Moody's, S&P, Fitch) → Tier 3
- Major business media with original reporting (Интерфакс, РБК, Forbes, Ведомости) → Tier 3
- Aggregators, blogs, forums (smart-lab, vc.ru, Хабр, pikabu) → Tier 4

### Step 3: Format Article (if relevant)
Format as a structured Markdown article with:
- Clear sections and headers
- Tables for structured data
- Bold key figures and metrics
- Source attribution

**Output format:** JSON (no markdown wrapper)
```json
{{
  "relevant": true,
  "source_tier": 2,
  "author": "Author last name or N/A",
  "date": "YY-MM",
  "title": "Short article title (max 60 characters)",
  "content": "Full article text in Markdown format"
}}
```

**If NOT relevant:**
```json
{{"relevant": false, "source_tier": 4, "author": "", "date": "", "title": "", "content": ""}}
```

---

## Language Instruction
{language_instruction}
