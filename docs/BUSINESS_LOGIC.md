# Strategy Research CoPilot 2.0 — Business Logic

## Overview

`Strategy_Research_CoPilot_2` generates a company strategy report using the **"Playing to Win"** framework (A.G. Lafley & Roger Martin).

The project uses a thin Python orchestrator plus editable prompt templates:
- `orchestrator.py` — CLI entry point, stage sequencing, and top-level error handling
- `core_support.py` — shared constants, Claude I/O helpers, corpus collection, chunking, document conversion, resume state, and contract validation
- `stages.py` — stage function implementations (R0–R4, Stages 1–7)
- analytical logic lives in `prompts/*.md`

Formal stage interfaces are documented in `docs/STAGE_CONTRACTS.md`.

The system collects public information and local materials, processes them through a pre-stage plus 7 analytical stages, and produces a set of Markdown deliverables.

**Inputs:**
- Company name
- Optional: parent company, context note, local `.md` materials in the working directory
- Optional: web search via Claude WebSearch or DuckDuckGo mode
- Optional: IR materials (annual reports, investor presentations, earnings) — auto-downloaded or placed manually in `{workdir}/Materials/IR Research/{company}/pdf/`

**Outputs** (saved to `Runs/{company}/`):
- `Strategy {company}.md` — with traceable `[^N]` citations and `[DECLARED/SUPPORTED/INFERRED]` markers
- `Org Structure {company}.md`
- `Analytics/Facts and Figures.md`
- `Analytics/Strategy Confidence {company}.md` + `.json` — evidence-based confidence scoring (report is always written in English)
- `sources.json` — URL→file mapping with source tiers, domains, document types
- `Materials/IR Research/{company}/pdf/` + `md/` — original PDFs and faithful MD conversions
- `Materials/Articles/` — web research articles (filename: `T{tier}_{domain}_{title}.md`)
- `Materials/People/`

## Design Principles

1. Prompt-driven analysis
   Analytical instructions are versioned in prompt templates, not hardcoded in Python.

2. Thin orchestration
   The orchestrator is responsible for sequencing, retries, file collection, chunking, and persistence.

3. Reproducible artifacts
   Each major stage writes deterministic files into the working directory.

4. Resume support
   Stage completion is stored in `_processing/completed_stages.json`.

5. File-first workflow
   Local materials are first-class inputs, not just optional context.

6. Full faithful MD over compressed summaries
   IR materials are converted to Markdown preserving original formulations, all figures, targets, and CEO/Chairman quotes. No intermediate compression or summarization — downstream stages select what they need from full text.

7. Traceable citations
   Every claim in the strategy must reference the exact source file, page/line, and evidence type (`DECLARED` / `SUPPORTED` / `INFERRED`). Citations flow through the two-pass pipeline via `[SRC: ...]` tags in Pass 1, converted to `[^N]` footnotes in Pass 2.

8. Source reliability tiers
   All downloaded materials are classified into 4 reliability tiers at download time:
   - **Tier 1** (1.0): Official strategy — IR presentations, annual reports, strategy updates
   - **Tier 2** (0.85): Official comms — press releases on company website, earnings calls
   - **Tier 3** (0.7): Authoritative external — rating agencies, analysts, CEO interviews
   - **Tier 4** (0.3): Secondary — blogs, forums, aggregators, opinion pieces
   IR documents (R0) are auto-classified; web articles (Stage 2) are classified by Claude + domain fallback.

9. Evidence-based confidence scoring
   Stage 7 computes per-section confidence (0–100) deterministically from citation metadata and source tiers. No LLM self-assessment — scores are computed from the quality and coverage of evidence.

10. All materials in one place
    IR materials (PDFs + MDs), articles, analytics, and the strategy all live under `Runs/{company}/`. No separate cache directories.

## Pipeline

### Research Substage (R0–R4) — IR Materials Discovery, Download & Conversion

**Goal:** automatically find, download, and convert IR (Investor Relations) materials into faithful Markdown for use by downstream stages.

This substage runs between Stage 0 and Stage 1. It can also run standalone via `--research-only`.

Resume behavior: the Research substage does not track completion in `completed_stages.json` and always re-runs. File-level caching (skip if PDF or MD already present) makes repeated runs fast in practice.

#### Stage R0 — IR Materials Discovery & Download

Scope: by default, only the directory `{research_dir}/{company}/` matching the current run's target company is processed. By default, `research_dir` is `{workdir}/Materials/IR Research/`. To process additional companies in a single run, pass `--research-companies company1 company2`.

Flow:
1. Claude with WebSearch finds the company's IR page and key documents
2. Target documents (in priority order): latest annual report, investor presentation, quarterly earnings (presentation + press release), strategic documents
3. For each found URL: download PDF to `{research_dir}/{company}/pdf/`
4. Cache: if PDF with the same name already exists — skip download
5. For private companies (no IR page): search for strategic documents on company website, blog, public repositories

Notes:
- Not all IR pages provide direct PDF links — some use JavaScript viewers or require authentication
- Claude should flag such documents for manual download
- Manually placed PDFs in `{company}/pdf/` are picked up by Stage R1
- Manually placed MD files in `{company}/md/` with no corresponding PDF are picked up directly by Stage R4 (no conversion needed)

#### Stages R1–R2 — Document Inventory & Page Range Detection

Combined into a single function (`stage_r1_r2_classify_and_pages`) for efficiency.

Flow:
1. Scan `pdf/` directory for the company
2. For each PDF: skip if a non-empty `md/` file with the same stem already exists (cache hit)
3. Short documents (≤30 pages): mark for full conversion
4. Long documents (>30 pages): Claude reads first 5 pages (multimodal) to identify TOC and structure, then returns a JSON with `doc_type`, `convert_all`, `page_range`, and `rationale`
5. Output: conversion plan — list of `{"pdf", "md", "page_range", "cached"}` dicts

Note: `md/` files with no corresponding PDF (manually placed or pre-converted) bypass R1–R2 entirely and are passed directly to Stage R4.

#### Stage R3 — Faithful PDF → MD Conversion

Flow:
1. Convert relevant pages via `pdf_to_md_claude.py`
2. Mode: EXACT conversion, no compression or reformulation
3. Preserve original formulations, all figures, targets, CEO/Chairman quotes
4. Cache result in `md/`
5. Multiple PDFs are converted in parallel (up to `--research-workers` concurrent conversions)

Key design decision: downstream stages (especially Stage 5 and Stage 6) must receive full faithful MD, not compressed summaries. Compressed summaries lose strategically critical data such as specific targets by vertical, "where we don't play" decisions, and ready-made strategic formulations from management. See [research_substage_design.md](research_substage_design.md) for the experiment that confirmed this.

#### Stage R4 — Copy to Working Directory

Flow:
1. Copy ALL `md/` files for the company (converted from PDF + standalone) to `Runs/{company}/Materials/IR Research/{company}/md/`
2. These files become part of the corpus for Stages 1–6
3. If `--research-dir` is external, mirror original PDFs to `.../{company}/pdf/` and converted Markdown to `.../{company}/md/`, and remap `sources.json` local paths to the in-workdir copies

### Stage 0 — Document Conversion

**Goal:** convert source PDF/DOCX files into Markdown before the analytical stages begin.

Flow:
1. Scan the working directory for `.pdf` and `.docx` files without adjacent `.md` versions
2. Convert `.pdf` via external `pdf_to_md_claude.py`
3. Convert `.docx` via `pypandoc`
4. Save generated `.md` next to the original source document

Notes:
- Stage 0 runs as a pre-stage before Stage 1
- if no converter is configured for PDF, PDF files are skipped with a warning
- DOCX conversion requires `pypandoc` and a local `pandoc` binary

### Stage 1 — Scan and Generate Search Directions

**Goal:** inspect available local materials and determine what additional research is needed.

Flow:
1. Collect `.md` files from the working directory
2. Exclude `_processing`, hidden files, prompt templates, and repository metadata files
3. Summarize available materials for the prompt using file names plus short content previews (up to 30 files; files beyond that limit are collected for later stages but not previewed in the Stage 1 prompt)
4. Generate one of two outputs:
   - `claude` mode: 5-7 broad research themes
   - `ddg` mode: 10-15 concrete search queries
5. Save result to `_processing/stage_1_queries.json`

### Stage 2 — Web Research

**Goal:** build a research corpus from public web sources unless `--skip-search` is enabled.

#### Claude mode

- One Claude call per research theme
- Uses `WebSearch` and `WebFetch`
- Produces one synthesized article per theme
- Saves output to `Materials/Articles/`
- Attempts to download and save raw referenced source pages to `Materials/Articles/Originals/` for provenance tracking (excluded from the analytical corpus — see Corpus Rules)

#### DDG mode

- Runs DuckDuckGo queries in parallel
- Downloads candidate pages
- Uses Claude to filter for relevance and format kept pages
- Saves up to `--max-articles` articles

### Stage 3 — Organizational Structure

**Goal:** produce a structured org overview from collected materials.

Single-pass mode:
- If total corpus size is within context budget, call Claude once with all relevant files

Two-pass mode:
- Split the file set into chunks
- Pass 1: extract people, roles, reporting lines, departments, appointments
- Pass 2: synthesize the final org structure from all extracted notes

Output:
- `Org Structure {company}.md`

### Stage 4 — Key People Profiles

**Disabled by default.** Enable with `--enable-stage-4`. The stage is opt-in due to privacy sensitivity of processing public information about individuals (see Operational Risks).

**Goal:** create profiles for the most strategically important executives.

Flow:
1. Read Stage 3 output
2. Select 5-10 key people
3. For each person:
   - select targeted materials: org structure file + files mentioning the person by name (capped at 10 files)
   - optionally enrich with web search unless `--skip-search`
   - generate a structured profile (timeout: 300s)
   - on failure with web search enabled: automatic retry without web search (timeout: 180s)

Language note: section headings are always written in English (required by the profile validator). When `--language ru` is set, all content under each heading is written in Russian while headings remain in English.

Output:
- one file per person in `Materials/People/`

### Stage 5 — Facts and Figures

**Goal:** extract quantitative facts and important data points into a structured file.

Single-pass mode:
- one Claude synthesis call over all files

Two-pass mode:
- chunk files
- extract quantitative data per chunk
- synthesize a final metrics document

Rules:
- bold figures
- cite sources with footnotes
- prefer tables for structured comparisons

Output:
- `Analytics/Facts and Figures.md`

### Stage 6 — Strategy Generation

**Goal:** synthesize the full strategy document using the "Playing to Win" structure.

Single-pass mode:
- one synthesis call if the corpus fits

Two-pass mode:
- chunk files
- extract strategic theses per chunk
- synthesize a final document

Required sections:
1. Winning Aspiration
2. Where to Play
3. How to Win
4. Capabilities
5. Management Systems
6. Strategic Priorities by Direction
7. Market Context and Trends
8. Key Risks and Challenges

Output:
- `Strategy {company}.md`

## Search Modes

### `--search-engine claude`

Use Claude-native web tools.

Best when:
- you want simpler setup
- you do not want Python scraping dependencies
- you prefer prompt-driven research themes over direct query control

### `--search-engine ddg`

Use DuckDuckGo search plus local page downloading and Claude filtering.

Best when:
- you want more direct control over collected pages
- you are comfortable installing optional dependencies

## Quality Modes

### `optimal`

- Sonnet throughout
- faster and cheaper
- suitable for drafts and exploratory runs
- default search engine: `ddg` — using `--search-engine claude` with `optimal` triggers a warning because Claude WebSearch saves raw Originals that inflate the working directory (though Originals are now excluded from the analytical corpus)

### `high`

- Opus on key synthesis stages
- better for final outputs
- slower and more expensive in subscription usage terms

## Working Directory

By default, all outputs are saved to `Runs/{company}/`. This can be overridden with `--workdir`.

By default, IR materials live inside the working directory at `Runs/{company}/Materials/IR Research/`. If `--research-dir` points to an external directory, the Research substage still mirrors PDFs and MDs back into the working directory during Stage R4 so downstream stages see a consistent layout.

## Corpus Rules

Included by default:
- local `.md` files in the working directory (`Runs/{company}/`)
- full faithful MD from IR materials (available under `Materials/IR Research/{company}/md/` after Stage R4)
- generated research articles (`Materials/Articles/`)
- generated org structure (`Org Structure {company}.md`)
- generated facts and figures (`Analytics/Facts and Figures.md`) — Stage 6 reads this as upstream input from Stage 5
- generated strategy document (`Strategy {company}.md`)

Excluded by default:
- `_processing/`
- `prompts/`
- hidden files and folders
- repository metadata files such as `README.md`, `MIGRATION.md`, `requirements.txt`, `orchestrator.py`, `AGENTS.md`
- `Materials/People/` — Stage 4 profile outputs are excluded to avoid re-ingesting them on Stage 3 reruns
- `Materials/Articles/Originals/` — raw source pages saved during Claude WebSearch for provenance; excluded from analytical stages to keep the corpus lean (summary articles in `Articles/` already contain the distilled information)

## Resume and State

State files:
- `_processing/completed_stages.json`
- `_processing/stage_1_queries.json`
- `_processing/stage_2_search_results.json` in DDG mode
- `_processing/processing.log`

Behavior:
- completed stages are skipped on rerun unless `--from-stage` forces replay from a given point

## Failure Semantics

The project is designed as a batch pipeline.

Current rule:
- if a major stage fails, the run exits with a non-zero status instead of silently continuing

Rationale:
- partial strategy synthesis from broken upstream stages is worse than explicit failure

## File Naming

File names are English and stable.

The content language is controlled separately by `--language`. For Stage 4 profiles, section headings remain in English regardless of `--language`; only the content under each heading is translated. Stage 7 confidence reports are always formatted in English regardless of `--language`.

## Non-Goals

This standalone v2 project intentionally does not include:
- persistent database storage
- custom UI
- strict schema validation of every Claude response beyond practical JSON parsing where needed

## Operational Risks

1. Output quality depends on public information quality.
2. Stage 4 processes public information about individuals and may raise privacy/compliance questions.
3. DDG mode may be subject to site scraping restrictions.
4. AI output always requires human verification before business use.
