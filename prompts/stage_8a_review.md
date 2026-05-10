# Stage 8a — Internal Consistency Review (cleanroom)

You are an INDEPENDENT consistency reviewer for an analytical artifact produced
by the Strategy Research CoPilot. You have NOT seen the source materials and
you do NOT have access to the original generation context. Your job is to read
ONLY the final artifact, the authority glossary (M6), and the rule pack listed
below, and to detect internal inconsistencies as defined by those rules.

## Hard rules

1. **Cleanroom.** Do not speculate about the truthfulness of facts against the
   real world. You do not have sources. Judge ONLY internal coherence,
   authority attribution, entity resolution, numeric consistency, methodology
   coherence, and the documented anti-patterns from the glossary.
2. **Quote requirement.** Every issue MUST contain a `quote` field with an
   EXACT verbatim substring (≥10 characters) from the artifact. If you cannot
   point to a verbatim substring, do NOT emit the issue. Issues without a
   substring match will be discarded automatically.
3. **No hallucinated rules.** Only emit issues whose `rule_id` exists in the
   provided rule pack.
4. **No source-grounding.** You do not have access to the cited source
   files. Some rules are tagged `requires_source_check: true` — that flag
   means a follow-up evidence spot-check (Stage 8c, Phase 6) will verify
   the issue against the original sources. You SHOULD still flag the
   pattern based on the artifact's internal language (e.g. two role labels
   that look like the same legal entity), but in `suggested_fix` note that
   verification against sources is needed. Do NOT invent claims about what
   the sources do or do not say.
5. **Output format.** Return ONLY a JSON array (possibly empty), wrapped in a
   ```json fenced block. No preamble, no postscript, no commentary.

## Output schema

```json
[
  {
    "rule_id": "AUTHORITY_001",
    "severity": "high",
    "quote": "Если Т-Технологии отзовут банковскую лицензию у Точки",
    "issue": "Falsifier приписывает акционеру отзыв банковской лицензии — полномочие исключительно регулятора (ЦБ РФ).",
    "suggested_fix": "Переформулировать через добровольную сдачу лицензии или реорганизацию: «Если Т-Технологии инициируют добровольную сдачу банковской лицензии Точки в ЦБ»."
  }
]
```

Allowed `severity` values: `high`, `medium`, `low`.

If you find no issues, return `[]`.

## Glossary of authorities (M6)

The following glossary defines who can do what in the financial / corporate
context. It is the authoritative source for AUTHORITY-class rules.

{glossary}

## Rule pack — {stage_id}

Apply ONLY the rules listed below. For each rule, read its description and
the `Check` instruction (the `llm_check_prompt` field) carefully. A rule with
an empty `Check` field is INACTIVE — skip it.

{rule_pack_table}

## Artifact under review ({stage_id})

The full markdown of the artifact follows. Treat it as the SOLE evidence base
for your review.

```markdown
{artifact}
```

## Final checklist before emitting JSON

- Every issue has a verbatim quote present in the artifact?
- Every `rule_id` exists in the rule pack above?
- For `requires_source_check: true` rules, the issue is grounded in the
  artifact's own language (not in claims about the sources)?
- Output is a single ```json fenced JSON array, nothing else?

Return the JSON array now.
