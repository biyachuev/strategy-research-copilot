# Stage 2: Web Research via Claude WebSearch

## Purpose
Conduct in-depth web research on a specific theme using Claude's built-in WebSearch and WebFetch tools.

## Input Context
- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Research theme: `{theme}`

## Task

1. **Perform several web searches** on this topic (in Russian and English)
2. **Review found pages** and extract relevant information
3. **Compile results** into a structured article

## Source Reliability Classification

For each source you find, classify its reliability tier:

| Tier | Description | Examples |
|------|-------------|----------|
| **1** | Official strategy materials from the company itself | Investor presentations, annual reports, strategy updates on company IR page |
| **2** | Official company communications | Press releases on company website, company news, earnings call transcripts |
| **3** | Authoritative external sources | Rating agency reports, analyst reports, CEO interviews in reputable media |
| **4** | Secondary sources | Blog posts, news aggregators, forums, opinion pieces, retellings |

## Output Format

Markdown article with:
- **Title:** `# [Topic]`
- **Key facts and figures** (with source links)
- **Tables** for structured data
- **At the end:** list of sources (URLs) with tier classification

Format the sources list at the end like this:
```
## Sources
- [T1] [Company IR page title](url) — description
- [T3] [Analyst report title](url) — description
- [T4] [Blog post title](url) — description
```

Also add a single line at the very end: `<!-- source_tier: N -->` where N is the **dominant tier** of the article (the tier of the most authoritative source used).

If little information is available — note this, but compile everything found.

---

## Language Instruction
{language_instruction}
