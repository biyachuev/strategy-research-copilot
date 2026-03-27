# Stage 6: Strategy Generation

## Purpose
Synthesize all materials into a full strategy document following the "Playing to Win" framework (A.G. Lafley & Roger Martin).

## Input Context
- Company name: `{company}`
- Parent company (optional): `{parent_company}`
- Additional context: `{context}`
- Materials: All `.md` files in the working directory

---

## Document Structure

**5 mandatory sections + 3 additional ones**

Each main section **MUST** start with a "**What this is:**" description.

---

## 1. WINNING ASPIRATION

**What this is:** The ambitious goal that defines the company's purpose. What is our goal? Why are we in this game?

- Formulate the main ambition in one paragraph
- **Key Win Indicators (North Star Metrics):**

| Metric | Current | Target |
|--------|---------|--------|
| ...    | ...     | ...    |

- Role of the company/division within the group (if this is a division)

---

## 2. WHERE TO PLAY

**What this is:** Choice of markets, segments, channels, and geographies. Which markets, customers, and channels do we compete in?

### Playing Fields (verticals/directions)

### Customer Segments

| Segment | Focus | Sales Model |
|---------|-------|-------------|
| ...     | ...   | ...         |

### Product Markets

| Segment | Products | Position |
|---------|----------|----------|
| ...     | ...      | ...      |

### Where We Do NOT Play (strategic exclusions)

### Geography

---

## 3. HOW TO WIN

**What this is:** Unique value proposition and competitive advantage. What is our unique edge? How do we outcompete rivals on chosen fields?

### Strategic Bets (by direction)
For each bet: market context, position, winning mechanism

### Overall Competitive Advantages

| Advantage | Description |
|-----------|-------------|
| ...       | ...         |

---

## 4. CAPABILITIES

**What this is:** Unique competencies required to win. What capabilities do we need to execute the strategy?

### Technology Capabilities

### Product Capabilities

### Commercial Capabilities

### Data Management

---

## 5. MANAGEMENT SYSTEMS

**What this is:** Processes, structures, and metrics supporting the strategy. How do we manage execution?

### Corporate Architecture

### Key Management Metrics

| Level | Metrics |
|-------|---------|
| ...   | ...     |

### Processes

---

## 6. STRATEGIC PRIORITIES BY DIRECTION

For each key direction — table:

| Parameter | Description |
|-----------|-------------|
| Where to play | ... |
| How to win | ... |
| Metric | ... |

---

## 7. MARKET CONTEXT AND TRENDS

### Macro Environment

### Key Market Trends

---

## 8. KEY RISKS AND CHALLENGES

| Risk | Description | Mitigation |
|------|-------------|------------|
| ...  | ...         | ...        |

---

## Summary

> Brief concluding paragraph

---

## Rules

1. **All figures MUST come strictly from the materials** — do not invent anything
2. **Cite sources** using markdown footnotes: add `[^N]` after the statement
3. **Citation format — CRITICAL:**
   - Every `[^N]` MUST reference the **exact source filename** from the file listing provided to you
   - Include **page/slide number** (from `<!-- Страницы X–Y -->` markers in converted PDFs) or **line numbers** in the source file
   - Format: `` [^N]: [DECLARED] `filename.md`, стр. X / строки Y–Z — краткое описание тезиса ``
   - Evidence markers — CRITICAL for confidence scoring:
     - `[DECLARED]` — company explicitly states this strategy, target, or priority in the document
     - `[SUPPORTED]` — fact/data supports the thesis but doesn't state it as strategy directly
     - `[INFERRED]` — thesis is reconstructed/inferred by the analyst from indirect evidence
   - For web articles: `` [^N]: [SUPPORTED] `filename.md`, строки Y–Z — описание ``
   - Do NOT invent generic descriptions like "IR Research, октябрь 2025" — reference the actual file you read
   - If multiple files support one fact, cite all: `` [^N]: [DECLARED] `file1.md`, стр. 3; [SUPPORTED] `file2.md`, стр. 7 — описание ``
4. **Use tables** for structured data
5. **Style:** professional, analytical, specific
6. **If data for a section is insufficient** — state this, but provide the best possible assessment

---

## Two-Pass Processing (for large material sets)

### Pass 1: Extract Strategic Theses
From each chunk of materials (~80,000 chars), extract key strategic theses grouped by 5 Play to Win sections:

1. **Winning Aspiration** (goals, ambitions, KPIs)
2. **Where to Play** (markets, segments, products, geography, exclusions)
3. **How to Win** (competitive advantages, bets, mechanisms)
4. **Capabilities** (competencies, technologies, team)
5. **Management Systems** (structure, metrics, processes)

Also extract: market context, trends, risks. Preserve specific figures and sources.
**For EVERY thesis, record the source filename, location, and evidence type** (page/slide/line number).
Format: `thesis text [SRC: filename.md, стр. X, DIRECT]` or `[SRC: filename.md, стр. X, INDIRECT]`
- DIRECT = company explicitly states this as strategy/target/priority
- INDIRECT = inferred from data, actions, or third-party analysis

### Pass 2: Synthesize Strategy
Combine all extracted strategic theses into the final strategy document.
Convert `[SRC: ...]` markers from Pass 1 into proper `[^N]` footnotes with full source references.

---

## Language Instruction
{language_instruction}
