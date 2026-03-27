# Stage Contracts

This document defines the operational contract for each stage in `Strategy_Research_CoPilot_2`.

Its purpose is to keep four things aligned:
- `orchestrator.py`
- `prompts/*.md`
- tests
- user-facing documentation

If a stage changes structurally, this file should be updated together with code and tests.

## Contract Rules

1. Prompt wording may evolve without changing the contract.
2. Input shape, allowed tools, output format, and failure behavior are contract-level concerns.
3. If a stage returns structured data, the expected structure must remain stable unless the orchestrator is updated too.
4. If a stage fails contract validation, it must not be marked complete.

## Stage R0

### Purpose

Discover and download IR (Investor Relations) materials for the target company.

### Inputs

- `company`
- optional `context`
- `research_dir` (default: `{workdir}/Materials/IR Research`)
- optional `research_companies` filter

### Allowed Tools

- Claude CLI with `WebSearch` and `WebFetch`
- `requests` for PDF download

### Output

- PDF files in `{research_dir}/{company}/pdf/`

### Output Contract

Claude must return JSON array of objects:
- `url` — direct link to PDF (or `null` if manual download required)
- `filename` — descriptive filename: `Company_DocType_Year.pdf`
- `type` — one of: `annual_report`, `presentation`, `press_release`, `strategic_doc`
- `description` — brief description

Maximum 6 documents per company.

### Failure Behavior

- URL returns non-PDF content: skip with warning
- download timeout/error: skip with warning, continue with other documents
- no documents found: log warning, continue (downstream stages work with whatever materials are available)
- Stage R0 is best-effort and does not block the rest of the run

---

## Stages R1–R2

Stages R1 and R2 are combined into a single function (`stage_r1_r2_classify_and_pages`) for efficiency.

### Purpose

Inventory documents, classify by type, and detect strategically relevant page ranges.

### Inputs

- `{research_dir}/{company}/pdf/` and `md/` directories
- first 5 pages of each long PDF (multimodal read via Claude)

### Allowed Tools

- Claude CLI (multimodal PDF reading)

### Output

- JSON with page ranges per PDF

### Output Contract

JSON object per PDF:
- `doc_type` — one of: `annual_report`, `presentation`, `press_release`, `strategic_doc`, `other`
- `convert_all` — boolean (true for short documents ≤30 pages)
- `page_range` — range string (e.g., `"4-79"`, or `"1-15,25-40"`)
- `rationale` — brief explanation of why these pages were selected

### Failure Behavior

- unreadable PDF: skip with warning
- Claude fails to determine ranges: fall back to full conversion

---

## Stage R3

### Purpose

Convert relevant pages to faithful Markdown via `pdf_to_md_claude.py`.

### Inputs

- PDFs with page ranges from Stage R2
- `pdf_to_md_claude.py` converter

### Output

- MD files in `{research_dir}/{company}/md/`

### Output Contract

- exact conversion, no compression or summarization
- original formulations, all figures, targets, quotes preserved
- MD cached: if MD already exists for a PDF, skip conversion

### Failure Behavior

- converter not found: skip with warning
- conversion timeout: skip PDF with error
- partial conversion: keep whatever was produced

---

## Stage R4

### Purpose

Mirror company IR materials into the pipeline working directory.

### Inputs

- `{research_dir}/{company}/md/` files
- corresponding PDFs in `{research_dir}/{company}/pdf/` when `research_dir` is external

### Output

- if `research_dir` is inside the working directory: no copy, files are already in place
- if `research_dir` is external: PDFs mirrored to `Runs/{company}/Materials/IR Research/{company}/pdf/` and MD files mirrored to `Runs/{company}/Materials/IR Research/{company}/md/`

### Failure Behavior

- no MD files: skip (no error)

---

## Stage 0

### Purpose

Convert source documents into Markdown before analytical stages begin.

### Inputs

- `workdir`
- optional `--pdf-converter`
- optional `--model` override for PDF conversion

### Accepted Source Files

- `.pdf`
- `.docx`

Only files without an adjacent `.md` sibling are eligible.

### Tools / Dependencies

- external `pdf_to_md_claude.py` for PDF conversion
- `pypandoc` plus local `pandoc` for DOCX conversion

### Output

- one `.md` file next to each successfully converted source

### Failure Behavior

- missing PDF converter: log warning and skip PDF
- missing `pypandoc` or `pandoc`: log error and skip DOCX
- Stage 0 is best-effort and does not block the rest of the run by itself

## Stage 1

### Purpose

Inspect available materials and generate search directions.

### Inputs

- `company`
- optional `parent_company`
- optional `context`
- `search_engine`
- local material summaries from up to 30 files

Material summaries must include:
- file name
- short content preview for readable files

### Allowed Tools

- no web tools required

### Output

JSON array of strings.

### Output Contract

For `claude` mode:
- 5-7 broad research themes
- not raw keyword queries

For `ddg` mode:
- 10-15 concrete search queries
- suitable for direct use in search engine queries

### Failure Behavior

- non-JSON output: fail stage
- empty list: fail stage
- invalid type members: filter non-strings, fail if no valid strings remain

## Stage 2A

### Purpose

Run web research through Claude-native web tools.

### Inputs

- list of Stage 1 themes
- `company`
- optional `parent_company`
- optional `context`
- `language`

### Allowed Tools

- `WebSearch`
- `WebFetch`

### Output

- one Markdown article per theme in `Materials/Articles/`
- opportunistic raw source pages in `Materials/Articles/Originals/`

### Output Contract

- article must be non-trivial text
- per-source tiers should be recoverable either from the `## Sources` list (`- [Tn] ...`) or from the fallback `<!-- source_tier: N -->` comment
- article may include links that are later downloaded into `Originals/`

### Failure Behavior

- theme with empty/short output is treated as failed item
- stage fails if no articles are saved

## Stage 2B

### Purpose

Run DuckDuckGo-based search, download pages, and keep only relevant results.

### Inputs

- list of Stage 1 search queries
- `company`
- optional `context`
- `language`
- `max_articles`

### Allowed Tools

- external DDG search package
- `requests`
- `trafilatura`
- Claude CLI for relevance filtering and formatting

### Output

- saved Markdown articles in `Materials/Articles/`
- intermediate DDG search results in `_processing/stage_2_search_results.json`

### Output Contract

Claude filtering step must return JSON object with:
- `relevant`
- `author`
- `date`
- `title`
- `content`

If `relevant` is false, the page is discarded.

### Failure Behavior

- missing DDG dependencies: fail stage
- invalid filter JSON: discard candidate
- stage fails if no articles are saved

## Stage 3

### Purpose

Build the organizational structure document.

### Inputs

- all collected Markdown materials
- `company`
- optional `parent_company`
- optional `context`
- `language`

### Allowed Tools

- Claude CLI

### Output

- `Org Structure {company}.md`

### Output Contract

Expected content should cover, where available:
- top-level structure
- leadership roles
- business lines / reporting lines
- recent appointments or departures

Two execution modes:
- single-pass when corpus fits context
- two-pass when corpus exceeds context threshold

In two-pass mode:
- pass 1 extracts people, roles, departments, reporting lines
- pass 2 synthesizes final output

### Failure Behavior

- empty Claude result: fail stage
- no output file written on failure

## Stage 4

### Purpose

Generate profiles for strategically important executives.

### Inputs

- Stage 3 org structure file
- all local Markdown materials
- `company`
- optional `context`
- `language`
- optional web search if `--skip-search` is false

### Allowed Tools

- Claude CLI
- optional `WebSearch`
- optional `WebFetch`

### Output

- 5-10 people selected from org structure
- one Markdown profile per person in `Materials/People/`

### Output Contract

Selection step must return JSON array of objects:
- `name`
- `position`

Profile generation must:
- start with `### General Information`
- follow the expected section structure from the prompt
- avoid meta-commentary

### Failure Behavior

- missing org structure file: stage skipped / no output
- invalid selection JSON: fail stage
- too-short profiles are skipped individually
- stage fails if enabled but no profiles are saved

## Stage 5

### Purpose

Extract quantitative facts and figures into a structured analytics document.

### Inputs

- all Markdown materials
- `company`
- optional `context`
- `language`

### Allowed Tools

- Claude CLI

### Output

- `Analytics/Facts and Figures.md`

### Output Contract

Expected document behavior:
- structured sections
- bold figures
- source footnotes
- tables where useful
- each footnote must reference an exact `.md` filename and include a page/slide/line location

Two execution modes:
- single-pass synthesis
- two-pass extraction + synthesis

### Failure Behavior

- empty Claude result: fail stage

## Stage 6

### Purpose

Generate final strategy document using the Playing to Win framework.

### Inputs

- all Markdown materials
- `company`
- optional `parent_company`
- optional `context`
- `language`

### Allowed Tools

- Claude CLI

### Output

- `Strategy {company}.md`

### Output Contract

Expected sections:
1. Winning Aspiration
2. Where to Play
3. How to Win
4. Capabilities
5. Management Systems
6. Strategic Priorities by Direction
7. Market Context and Trends
8. Key Risks and Challenges

Rules:
- no invented figures
- source footnotes
- each footnote must reference an exact `.md` filename, include a page/slide/line location, and include an evidence marker (`DECLARED` / `SUPPORTED` / `INFERRED`)
- professional analytical tone

Two execution modes:
- single-pass synthesis
- two-pass extraction + synthesis

### Failure Behavior

- empty Claude result: fail stage

## Stage 7

### Purpose

Compute evidence-based confidence scores for the generated strategy.

### Inputs

- `Strategy {company}.md`
- `sources.json`
- `company`
- `language` (accepted for CLI consistency, but the report itself is always written in English)

### Allowed Tools

- pure Python only

### Output

- `Analytics/Strategy Confidence {company}.md`
- `Analytics/Strategy Confidence {company}.json`

### Output Contract

- deterministic scoring from citations and `sources.json`
- no Claude calls
- markdown report is always formatted in English

### Failure Behavior

- missing strategy file: stage logs an error and returns no output

## Cross-Stage Invariants

### Working Directory

Default working directory is `Runs/{company}/`. By default, IR materials are stored under `Runs/{company}/Materials/IR Research/`. If `--research-dir` points elsewhere, Stage R4 mirrors PDFs and MDs back into this in-workdir layout.

### File Corpus Rules

Included by default:
- local `.md` files in workdir (`Runs/{company}/`)
- full faithful MD from IR materials (in `Materials/IR Research/`)
- generated research outputs
- generated analysis outputs

Excluded by default:
- `_processing/`
- `prompts/`
- hidden files
- repository metadata files

### Resume Rules

- completed stages are tracked in `_processing/completed_stages.json`
- `--from-stage N` replays from stage `N`
- Stage 0 still runs before analytical stages, but only converts files missing `.md`

### Logging Rules

- console logging is always enabled
- `_processing/processing.log` is written unless `--clean` is set

### Change Policy

The following require coordinated updates to code, tests, and this file:
- changing output type of a stage
- changing stage count or ordering (including Research substage R0–R4)
- changing expected JSON structure
- changing resume semantics
- changing file layout of generated artifacts
- changing working directory defaults (Runs/ structure)
