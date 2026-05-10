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

- `Org Structure (Hypothesis) {company}.md`
- side-channel return to the orchestrator: `(artifact_path,
  M1ValidationOutcome)` tuple (Phase 4). M1 findings are surfaced to
  Stage 8a via ``run_consistency_review(precomputed_issues=...)``.

### Output Contract

Expected content should cover, where available:
- top-level structure
- leadership roles
- business lines / reporting lines
- recent appointments or departures

Execution pipeline (Phase 4):

1. **Stage 3a — JSON extraction.** LLM call (single-pass or two-pass
   depending on corpus size) returns a structured payload conforming
   to the schema documented in `prompts/stage_3a_org_structure_json.md`:
   `entities[]` (canonical registry with globally-unique `entity_id`),
   `shareholders[]`, `executives[]`, `circles[]`, `appointments[]`,
   `external_speakers[]`, and `metadata`.
2. **Schema validation.** `stages_m1.parse_and_validate_schema` checks
   key presence, types, required-field invariants, evidence-quote
   minimum length, `entity_id`/`entity_id_ref` referential integrity,
   `entity_type` enum, etc. Failure is recoverable: the orchestrator
   retries 3a with structured feedback, up to `MAX_STAGE_3A_RETRIES = 2`
   attempts total.
3. **M1 domain validator.** `stages_m1.validate_stage_3_entities`
   runs three deterministic checks:
   - **ENTITY_001:** duplicate entities via alias-set intersection or
     case/whitespace-normalised legal_name match → blocking high.
   - **NUMERIC_001:** sum of `shareholders[].share_pct` within
     100% ±0.5pp. Mismatch without any disclaimer (`data_completeness ==
     "full"`, no row with `is_partial: true`, no meaningful
     `metadata.notes`) → blocking high. With a disclaimer →
     non-blocking medium. Placeholders like `"-"` / `"n/a"` do NOT
     count as disclaimers.
   - **METHODOLOGY_001:** the same org unit (normalised `unit_name`)
     appearing under both `category="named_leader"` and
     `category="unnamed_leader"` rows of `circles[]` → blocking high.
     A complementary entity-overlap check (the same `entity_id`
     appearing both as a `named_leader` and as an `unnamed_member`
     across circles) is also reported as METHODOLOGY_001 blocking
     high; a fixture may trigger one or both branches.

   Setup-level errors (missing required rule in pack, invalid
   severity) raise `ValueError` and the stage fails — same path as
   malformed YAML in Phase 2 / broken regex in Phase 3.
4. **Retry-on-blocking-finding.** Any blocking M1 finding sends the
   stage back to 3a with `render_blocking_feedback(outcome)` appended
   to the prompt. Same retry budget as schema failure.
5. **Stage 3b — markdown render.** Once a payload passes both checks
   without blocking findings, a single LLM call against
   `prompts/stage_3b_org_structure_render.md` produces the final
   markdown from the validated JSON. Stage 3b receives ONLY the JSON
   (not the source materials) — the "no prose-only facts" invariant
   is enforced at the prompt level (Phase 4) and may be hardened with
   a deterministic post-check in Phase 4.5 if needed.

Two execution modes (within 3a):
- single-pass when corpus fits context
- two-pass when corpus exceeds context threshold (extraction is
  cached on disk via `_processing/_extracts_extract/`, so retries
  do not re-run pass 1).

### Failure Behavior

- empty Claude result for 3a after all retry attempts: fail stage,
  no artifact written, Stage 8a is **not** invoked (per Phase 4
  T4/T12). The orchestrator exits with status 1.
- schema validation fails on every retry: same as above.
- blocking M1 finding persists after every retry: same as above.
- Stage 3b returns empty markdown: fail stage, no artifact, no
  Stage 8a.
- M1 setup error (rule pack missing/malformed): fail stage.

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

- 2-10 people selected from org structure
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

## Stage 8a — Internal Consistency Review

### Purpose

Cleanroom LLM-based review of a freshly produced artifact (Stage 3, 5, or 6)
against a stage-specific rule pack and the M6 authority glossary. Detects
internal inconsistencies (authority misattribution, entity-resolution
errors, numeric mismatches, unknown-vs-specifics conflicts, methodology
errors) without access to the original source materials.

Stage 8a is implemented as a reusable function in `stages_review.py`
(`run_consistency_review`), called from `orchestrator.py` after the relevant
generation stage succeeds. It is not a sequential stage in the pipeline
sense — it runs after each instrumented generation stage.

Since Phase 3 the rule pack has **two actuators per rule**: a deterministic
`forbidden_pattern` (M5-light regex preflight) and an `llm_check_prompt`
(cleanroom LLM review). Since Phase 4 a **third actuator source** flows in
through the `precomputed_issues` parameter of `run_consistency_review`:
issues produced by the M1 structural-JSON validator inside Stage 3
(`stages_m1.validate_stage_3_entities`). `run_consistency_review` runs
the regex pass first, then the LLM pass (only if any rule has a non-empty
`llm_check_prompt`), then merges all three sources — regex + LLM +
precomputed — into a single deduplicated list. Issues sharing the same
`(rule_id, normalized_quote)` are collapsed using source precedence
`m1_validator > regex > llm`: the higher-precedence entry contributes
`severity`, `quote`, `issue`, and `source`; lower-precedence entries
donate their `suggested_fix` and (as a fallback) their `issue` narrative
when the primary's are empty. Each issue carries a `source:
regex|llm|m1_validator` tag surfaced in the Sanity-check Report.

### Inputs

- final markdown artifact (e.g. `Org Structure (Hypothesis) {company}.md`)
- rule pack YAML for the stage (`rule_packs/stage_{3|5|6}.yaml`)
- authority glossary `prompts/_glossary_authorities.md` (M6)
- review prompt template `prompts/stage_8a_review.md`

Sources are intentionally NOT provided — Stage 8a is cleanroom. Source
verification is deferred to Stage 8c (Phase 6).

### Allowed Tools

- Claude CLI

### Output

For each reviewed artifact (Phase 2 covers Stage 3 and Stage 6 by default;
Stage 5 is wired-but-disabled and opt-in via `--review-stage-5`):

- `<Artifact-stem> Sanity-check Report.md` — adjacent to the artifact.
- on `high`-severity issues in default mode: a warning banner inserted at
  the top of the artifact, wrapped in
  `<!-- consistency_banner_start -->` / `<!-- consistency_banner_end -->`
  HTML markers (idempotent across reruns).
- cache file at `_processing/stage_8a_cache/<sha>.json` for reproducibility.

### Output Contract

`Sanity-check Report.md` structure:

1. H1 title.
2. Metadata bullets: `Stage`, `Artifact`, `Cache key` (16-char prefix), `Mode`.
3. `## Severity counts` table with rows `high / medium / low`.
4. Optional reviewer-error notice if Claude failed to respond.
5. `## Issues` — H3 block per issue ordered by severity (high → low),
   each containing the rule_id, severity, `Source:` line (`regex` |
   `llm` | `m1_validator`), narrative, blockquoted quote, and a
   `Suggested fix:` line.

Each issue (in the underlying JSON cache, for the LLM actuator) has:
`rule_id`, `severity` (`high|medium|low`), `quote` (verbatim ≥ 10
chars substring of the artifact), `issue`, `suggested_fix`. Issues
with `source="llm"` whose quote is not a verbatim artifact substring
are dropped automatically as a cleanroom-mode anti-hallucination
guard. Issues with `source="regex"` carry verbatim
`re.search().group(0)` matches by construction.

**Phase 4 — m1_validator quotes.** Issues with `source="m1_validator"`
arrive via the `precomputed_issues` parameter (Stage 3 only at present)
and may carry a **synthetic JSON-space quote** rather than a markdown
substring (e.g. `"shareholders[].share_pct sum = 105.00% (expected 100%
±0.5)"`). These quotes describe a deterministic finding in the 3a JSON
payload — not a literal phrase in the rendered markdown — and are
**exempt** from the cleanroom verbatim-substring check. Stage 8b
(Phase 5) auto-patch logic must therefore not assume an M1 quote is
substring-locatable in the artifact; patch decisions for M1 findings
follow a separate allowlist (proposal T14).

### Severity Policy

- default — high → status `completed_with_warnings`, banner inserted, run
  continues; medium/low → recorded in report only.
- `--strict-consistency` — high → status `failed`, the orchestrator
  exits with status 1 and downstream stages do not run.
- `--accept-high-severity` — high recorded in report without inserting the
  banner; status `completed`. Mutually exclusive with `--strict-consistency`.
- `--no-consistency-review` — Stage 8a is skipped entirely.
- `--review-stage-5` — opts Stage 5 into Stage 8a review (disabled by
  default in Phase 2).

### Cache Key

`SHA-256(document_content + rule_pack_yaml + glossary_md +
review_prompt_md + mode + severity_policy_version)`. Any change in any
input invalidates the cache automatically.

### Failure Behavior

- Claude reviewer call fails (network/timeout/empty response): the
  Sanity-check Report is still written (with an error notice), and the
  orchestrator treats the stage as `failed` (per Phase 2 policy — review
  is a hard gate; missing review is treated like missing validation).
- Rule pack missing or malformed YAML: stage `failed` (configuration error,
  not retried).

### Change Policy

The following require coordinated updates to code, tests, prompts, and
this section:
- adding/removing a stage from Stage 8a coverage;
- changing the severity policy semantics or default mode;
- changing the cache-key composition;
- changing the Sanity-check Report top-level structure.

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
