# Stage 3a: Organizational Structure — Structural JSON Extraction

## Purpose

Extract the organizational structure of the company from all collected
materials and return it as a single fenced JSON block conforming to the
schema below. This payload is the input to a deterministic validator
(M1) and the renderer (Stage 3b); it must be self-contained — Stage 3b
will see only this JSON, not the source materials.

## Input Context

- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory

## Output Contract

Return **exactly one** fenced JSON block with the structure:

```json
{
  "entities": [
    {
      "entity_id": "snake_case_unique_id",
      "legal_name": "Полное юридическое имя",
      "aliases": ["alias 1", "alias 2"],
      "entity_type": "person|legal_entity|trust|state|unknown"
    }
  ],
  "shareholders": [
    {
      "entity_id_ref": "snake_case_unique_id",
      "share_pct": 60.0,
      "is_partial": false,
      "evidence_quote": "verbatim quote (>= 10 chars) from source",
      "source_file": "source_filename.md"
    }
  ],
  "executives": [
    {
      "entity_id_ref": "snake_case_unique_id",
      "role": "Описание роли",
      "evidence_quote": "verbatim quote",
      "source_file": "source_filename.md"
    }
  ],
  "circles": [
    {
      "circle_id": "snake_case_unique_id",
      "unit_name": "RKO",
      "category": "named_leader|unnamed_leader",
      "named_leaders": ["entity_id_ref_1"],
      "unnamed_members": ["entity_id_ref_or_descriptor"],
      "evidence_quote": "verbatim quote",
      "source_file": "source_filename.md"
    }
  ],
  "appointments": [
    {
      "entity_id_ref": "snake_case_unique_id",
      "role": "Назначенная позиция",
      "action": "appointed|departed",
      "date": "YYYY-MM-DD or null",
      "evidence_quote": "verbatim quote",
      "source_file": "source_filename.md"
    }
  ],
  "external_speakers": [
    {
      "entity_id_ref": "snake_case_unique_id",
      "role": "Роль во внешней структуре (родитель / акционер)",
      "evidence_quote": "verbatim quote",
      "source_file": "source_filename.md"
    }
  ],
  "metadata": {
    "as_of_date": "YYYY-MM-DD or null",
    "data_completeness": "full|partial|sparse",
    "notes": "free-form caveats about gaps, dates, alias resolution"
  }
}
```

## Rules

1. **`entities[]` is the canonical registry.** Every `entity_id` must be
   globally unique across the registry. Use snake_case ASCII identifiers
   (e.g. `catalytic_people`, `ivanov_ii`).
2. **Other lists reference entities via `entity_id_ref`.** Any
   `entity_id_ref` that does not appear in `entities[].entity_id` will
   be rejected by the validator and the response will be regenerated.
3. **Aliases must be exhaustive.** If two source documents call the
   same legal entity by different names, list ALL the names in
   `entities[].aliases`. Do NOT create two separate `entities[]` rows
   for the same legal entity — the validator catches this via alias-set
   intersection.
4. **`shareholders[].share_pct`** — numeric (e.g. `60.0`), or `null` if
   undisclosed. Sum must equal 100% within ±0.5pp. If the sum cannot
   sum to 100% honestly:
   - set `is_partial: true` on the affected row(s), or
   - set `metadata.data_completeness` to `"partial"`, or
   - explain the cause in `metadata.notes` (e.g. "different snapshot
     dates", "direct vs indirect", "option program dilution").
   Placeholders like `"-"`, `"n/a"`, `"—"` do NOT count as disclaimers.
5. **`evidence_quote`** must be a verbatim substring (≥ 10 characters)
   from the source materials. No paraphrase.
6. **`circles[]`**: each row's `unit_name` is the *semantic* name of
   the org unit (e.g. `"RKO"`, `"Эквайринг"`, `"Бухгалтерия"`). The
   `circle_id` is a unique snake_case identifier for the ROW (not the
   unit). A unit must appear in EXACTLY ONE category (`named_leader`
   OR `unnamed_leader`) — the M1 validator compares normalised
   `unit_name` across rows and blocks if the same unit appears under
   both categories. If a leader was appointed mid-period, record the
   unit once with `category: "named_leader"` and document the
   transition in `metadata.notes`.
7. **`external_speakers`** captures parent/acquirer voices speaking
   publicly about this company. Use ONLY when distinct from the
   company's own management.
8. **Empty lists are fine** — return `[]` instead of omitting a key.

## Authority Guard-Rails (M3)

The same authority rules apply as in the markdown contract:

- Banking licenses are issued and revoked only by the regulator (in RF
  — Банк России, ст. 20 ФЗ «О банках»). Do not record a shareholder /
  parent company / board as an actor that "withdraws", "revokes", or
  "terminates" a banking license.
- Analysts and rating agencies (RAEX, ACRA, Markswebb, Frank RG)
  evaluate; they do not direct. Do not record them as obligating
  decisions.
- Management cannot approve strategy or dividends without the Board
  and shareholders' meeting.

## Unknown Data

If something is undisclosed, OMIT the row rather than fabricate.
`metadata.notes` is the right place to describe what is missing
(e.g. "Состав СД не публикуется"). Do not invent `entity_id`s for
unnamed roles.

## Final Self-Check Before Returning

1. Every `entity_id_ref` appears in `entities[].entity_id`.
2. Every `entity_id` in `entities[]` is unique.
3. Every `circle_id` in `circles[]` is unique.
4. No entity appears in both `circles[i].named_leaders` and
   `circles[j].unnamed_members`.
5. Shareholder `share_pct` values either sum to 100% ±0.5 or are
   explicitly disclaimed via `is_partial` / `data_completeness` /
   meaningful `notes`.
6. Every `evidence_quote` is ≥ 10 characters and verbatim.
7. Single fenced JSON block, no surrounding prose, no trailing
   commentary.

## Special Case: Division Analysis

If `{parent_company}` is specified, record both:
- the parent in `entities[]` with `entity_type: "legal_entity"`, and
- `shareholders[]` rows linking the parent to the company where
  applicable.

The renderer (Stage 3b) is responsible for laying out parent vs
subsidiary structure; your job is to surface the relationships in JSON.

## Language Instruction

{language_instruction}
