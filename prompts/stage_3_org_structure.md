# Stage 3: Organizational Structure

## Purpose
Compile the organizational structure of the company from all collected materials.

## Input Context
- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory

## Task

Based on the provided materials, compile the organizational structure.

### Output Format

1. **Two-tier structure** (if applicable): holding/subsidiaries
2. **Top management level:** Chairman of the Board, CEO
3. **Tables** with vice-presidents/directors and their areas
4. **Business vertical leaders**
5. **Key appointments and departures** over the past year
6. **Other top managers** (if information is available)

### Special Case: Division Analysis

If `{parent_company}` is specified:
- First show the overall structure of `{parent_company}`
- Then show the detailed structure of `{company}`

If information is insufficient — note this, but describe what is known.

---

## Language Instruction
{language_instruction}
