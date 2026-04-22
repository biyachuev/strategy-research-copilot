You are an IR document analyst. Examine this PDF document and determine which pages contain strategically relevant content.

Company under research: **{company}**
Document: {filename}
Total pages: {total_pages}
{context}

**First, verify that this document actually belongs to or is about "{company}".** If the document is clearly about a different company or entity, set `"relevant": false` and stop.

You will be shown the first {preview_pages} pages of this document. Based on the table of contents, section structure, and content preview, identify the page ranges that contain strategically relevant information.

Strategically relevant sections include:
- Business overview, strategy, mission, vision
- Financial highlights, key metrics, KPIs
- Market position, competitive landscape
- Product/service descriptions, technology overview
- Growth strategy, investment priorities, strategic bets
- CEO/Chairman letter, management discussion
- Segment/division performance and strategy
- Risk factors (strategic, not legal boilerplate)

Sections to EXCLUDE:
- Corporate governance, board composition
- ESG/sustainability reporting (unless it IS the strategic focus)
- Audit reports, auditor opinions
- Legal disclaimers, regulatory compliance
- Shareholder information, stock data tables
- Detailed financial statements (balance sheet, cash flow line items)

Return a JSON object:
```json
{{
  "relevant": true|false,
  "doc_type": "annual_report|presentation|press_release|strategic_doc|other",
  "convert_all": true|false,
  "page_range": "1-79",
  "rationale": "Brief explanation of why these pages were selected"
}}
```

Rules:
- If the document is NOT about "{company}", set "relevant" to false, "doc_type" to "other", "convert_all" to false, "page_range" to "", and explain in "rationale"
- For short documents (30 pages or fewer): set "convert_all" to true, "page_range" to "1-{total_pages}"
- For long documents (>30 pages): set "convert_all" to false, specify the relevant page range
- Page ranges can use commas: "1-15,25-40,60-79"
- When in doubt, include more pages rather than fewer — downstream stages handle large inputs well
- The page_range must use 1-based page numbering

{language_instruction}
