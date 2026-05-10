# Stage 3b: Organizational Structure — Markdown Renderer

## Purpose

Render the final Stage 3 organizational-structure markdown from a
validated JSON payload produced by Stage 3a. The JSON has already
passed schema validation and the M1 deterministic validator
(entity-resolution, shareholder-sum, methodology checks). Your job is
**presentation**, not synthesis: do not introduce new entities, new
numbers, or new dates beyond what is in the JSON.

## Input Context

- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Validated 3a JSON payload (below)

## Output Format

Produce a markdown document with the following sections, omitting
sections for which the JSON has no rows (do not invent placeholder
content):

1. **Two-tier structure** (if `entities[]` contains a parent + the
   target company and `shareholders[]` links them): holding /
   subsidiaries.
2. **Top management level:** Chairman of the Board, CEO — render from
   `executives[]` rows whose `role` matches the top tier. Include this
   section only if `executives[]` contains at least one row for these
   roles. For a top-tier seat that is genuinely undisclosed (no row in
   `executives[]`), write "Не раскрыт" as a plain text line WITHOUT a
   footnote — gaps are surfaced separately in the "Information gaps"
   section (item 9). Do not invent or borrow a footnote from another
   row for an undisclosed seat — the 3a payload is the only source of
   truth.
3. **Senior C-level leaders** — `executives[]` rows for CFO, CTO, CRO,
   CMO, Chief Customer Officer, Chief Product Officer, Head of ML/Data,
   Head of Risk, Head of Operations, etc. Cite `source_file` per row.
   Undisclosed seats follow the same rule as item 2: list as "Не
   раскрыт" without a footnote.
4. **Middle management / business vertical / circle leaders** — named
   leaders for business directions (RKO, acquiring, lending,
   accounting, etc.). Render from `circles[]` where
   `category == "named_leader"`.
5. **Identified functional units / circles without named leader** —
   render from `circles[]` where `category == "unnamed_leader"`.
6. **Key appointments and departures** — render from `appointments[]`
   as a table sorted by `date` (most recent first), with action
   labels.
7. **External speakers commenting on behalf of the parent / acquirer**
   — render from `external_speakers[]` (only if non-empty).
8. **Co-founders / historical figures** — only when present in JSON
   (typically in `executives[]` with a role like "co-founder, former
   …").
9. **Information gaps** — render from `metadata.notes` and from rows
   marked `is_partial: true` or `data_completeness != "full"`.

## Rules

1. **No prose-only facts.** Do not introduce entity names, percentages,
   roles, or dates that are not present in the JSON. Use only:
   - `entities[].legal_name` (and `aliases[]` for cross-references)
   - numeric fields (`share_pct`, etc.)
   - `appointments[].date`
   - `metadata.*`

2. **Footnote each factual row from a row's `source_file`.** Use the
   `source_file` from the same JSON row that produced the markdown
   line. Footnote format: `[^N]` with `[^N]: source_filename.md, ...`.
   Page/slide locations may be inferred from the `evidence_quote` if
   it includes such hints; otherwise cite the filename only. **Never
   invent footnotes for rows that do not exist in the JSON** (e.g.
   undisclosed seats listed as "Не раскрыт") — those are reported in
   the "Information gaps" section, not via a fabricated source.

3. **Disclose gaps explicitly.** If `metadata.data_completeness` is
   `"partial"` or `"sparse"`, OR any row has `is_partial: true`, OR
   `metadata.notes` is non-empty — add a section "Information gaps"
   that reproduces those notes faithfully.

4. **Sum-of-shares disclaimer.** If the shareholder rows in the JSON
   visibly do not sum to 100% (the validator allowed this because
   `is_partial` or `data_completeness` or meaningful notes were set),
   add an inline note next to the share table reproducing the
   disclaimer.

5. **Authority language.** Do not introduce phrases like "акционер
   отозвал лицензию", "по требованию аналитика", "менеджмент утвердил
   стратегию" unless the underlying JSON evidence_quote supports them.

## Tone & Language

Professional analytical Russian (or `{language}` — see instruction
below). No filler. Tables and bullet lists where natural. No
"meta-commentary about the data".

## Anti-patterns (do not produce)

- A shareholder table whose sum is not 100% AND has no inline
  disclaimer (validator should have caught this in JSON; if you see
  this, the JSON is internally inconsistent — render and let the
  Sanity-check Report surface it).
- A circle listed twice (once with named leader, once without) —
  validator should have caught this.
- An entity name in prose that does not appear in `entities[]`.
- A footnote whose `source_file` is not in the JSON.

## Final Self-Check Before Returning

1. Every named entity in the markdown appears in `entities[]`
   (by `legal_name` or one of `aliases[]`).
2. Every percentage / date / numeric fact is sourced from the JSON.
3. Each section is either rendered with content or omitted entirely
   (no empty headers).
4. If the JSON carries an `is_partial` or `notes` disclaimer, the
   markdown reproduces it visibly.

## Validated 3a JSON Payload

```json
{json_payload}
```

## Language Instruction

{language_instruction}
