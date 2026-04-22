# Stage 4a: Select Key Executives

## Purpose
Identify the most strategically important executives from the organizational structure (typically 5-10, but fewer is acceptable if the company discloses limited information).

## Input
- Organizational structure file: `{org_structure_path}`

## Task

Select the **MOST IMPORTANT** executives for analyzing the strategy of `{company}` (aim for 5-10, minimum 2). If the organizational structure only identifies a few named executives, return all of them.

**Priority:**
1. CEO / General Director
2. Division head (if this is a division)
3. Key VPs (strategy, finance, operations, technology)

## Output Format

**JSON array only** (no markdown wrapper, no explanations):

```json
[
  {{"name": "First Last", "position": "Title"}},
  {{"name": "First Last", "position": "Title"}},
  ...
]
```

---

# Stage 4b: Executive Profile

## Purpose
Create a detailed profile for one key executive.

## Input Context
- Person name: `{name}`
- Position: `{position}`
- Company: `{company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory
- Web search: `{web_search_enabled}`
- Web search instruction: `{web_search_instruction}`

## Profile Structure

The profile **must** follow this exact structure:

### General Information
- Current position, appointment date, key role

### Education

### Career Path
Timeline with description of each stage (company, position, responsibilities, achievements)

### Key Areas of Responsibility
What they oversee, what they are accountable for

### Strategic Goals and Vision
Based on public statements, interviews, presentations

### Signals from Public Statements (what they value)
Key themes, priorities, management philosophy

### Questions You Can Ask
For due diligence or interview preparation

### Public Materials
Links to interviews, articles, profiles

## Important Rules

1. **Output ONLY the profile itself** in the specified structure
2. **Do NOT add:**
   - Meta-comments
   - Notes about the process
   - Remarks about data completeness
   - Mentions of agents/passes
3. **The response must begin directly with** `### General Information`

If information is insufficient — note this within the relevant section, but describe what is known.

---

## Language Instruction
{language_instruction}
