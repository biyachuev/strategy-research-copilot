# Privacy Notice

This document describes how Strategy Research CoPilot processes personal data and third-party content.

## Overview

This tool is a **local, self-hosted research assistant**. It runs entirely on your machine. No data is sent to any server controlled by the project authors. However, data is sent to third-party services (Anthropic Claude API, web search engines, websites) as part of normal operation.

**You, the user, act as the data controller** for any personal data processed by this tool. The project authors provide the software only and have no access to your data.

---

## Stage 4: Executive Profiles

### What Data Is Collected

When Stage 4 is explicitly enabled (`--enable-stage-4`), the tool collects **publicly available** information about named executives, including:

- Name and current position
- Career history and education
- Public statements, interviews, and management philosophy
- Areas of responsibility

### Why Stage 4 Is Disabled by Default

Stage 4 is **opt-in** because it processes personal data about identifiable individuals. Even though this data is publicly available, data protection laws (GDPR, UK GDPR, CCPA, and others) still apply.

### Data Sources

Stage 4 only processes information from:

- Materials already collected in earlier pipeline stages (company IR documents, press releases, articles)
- Public web sources (when web search is enabled): company websites, news articles, publicly accessible professional profiles, press releases

The tool **does not** access private databases, paid services, social media APIs, or non-public information.

### Your Responsibilities as Data Controller

If you enable Stage 4, you assume responsibility for the lawfulness of personal data processing. Depending on your jurisdiction, you may need to:

#### Under GDPR / UK GDPR

- **Identify a lawful basis** for processing (Article 6 GDPR). Legitimate interest (Article 6(1)(f)) is the most likely basis, but requires a balancing test weighing your interests against the data subjects' rights.
- **Apply data minimization** (Article 5(1)(c)) — only process what is necessary for your analytical purpose.
- **Provide privacy information** to data subjects where feasible (Articles 13–14). Where direct notice is disproportionate (Article 14(5)(b)), document your reasoning.
- **Conduct a Data Protection Impact Assessment (DPIA)** if processing is likely to result in high risk to individuals (Article 35). Combining personal data from multiple public sources may qualify.
- **Respect data subject rights** — individuals may request access, rectification, or erasure of their data (Articles 15–17).

#### Under CCPA

- Be aware that publicly available information has a narrower exemption under CCPA than commonly assumed.
- If you are a business subject to CCPA, ensure your processing meets applicable requirements.

### Data Retention and Deletion

Generated executive profiles are stored as Markdown files in `Materials/People/` within your working directory.

**Recommendations:**

- **Delete profiles when no longer needed.** Do not retain personal data beyond your immediate analytical purpose.
- Use the `--auto-delete-profiles` flag to automatically delete saved Stage 4 profile files at the end of a pipeline run (profiles are included in upstream analysis stages before deletion).
- Be aware that deleting `Materials/People/` does **not** automatically remove names or personal data that may already appear in downstream outputs, logs, or source materials collected during the run.
- Use the `--clean` flag to delete all intermediate processing files after completion.

### Disclaimer in Generated Profiles

Every generated profile includes a built-in disclaimer stating that it is an AI-generated hypothesis based on public sources and may contain inaccuracies.

---

## Web Research (Stage 2)

### What Data Is Collected

During web research, the tool:

- Sends search queries to web search engines (via Claude WebSearch or DuckDuckGo)
- Fetches and extracts text content from web pages
- Stores extracted content as Markdown files in `Materials/Articles/`
- Records source URLs and metadata in `sources.json`

### Third-Party Services

| Service | Data Sent | Purpose |
|---------|-----------|---------|
| **Anthropic (Claude API)** | Prompts, file contents, search queries | AI analysis, web search (Claude mode) |
| **DuckDuckGo** | Search queries | Web search (DDG mode) |
| **Third-party websites** | HTTP requests with standard headers | Content extraction for analysis |

Data sent to these services is subject to their respective privacy policies and terms of service.

### Content Storage

Downloaded articles and IR documents are stored locally. You are responsible for:

- Compliance with copyright and Terms of Service of source websites
- Deleting stored materials when no longer needed
- Not redistributing stored content beyond fair use limits

---

## IR Materials (Research Substage R0–R4)

### What Is Downloaded

The Research substage automatically finds and downloads publicly available Investor Relations materials:

- Annual reports (PDF)
- Investor presentations (PDF)
- Earnings press releases (PDF)

These are converted to Markdown for analysis.

### Storage

IR materials are stored in `Materials/IR Research/{company}/pdf/` and `.../md/`. Manually placed PDFs are not re-downloaded.

---

## Data Flow Summary

```
Your Machine                          External Services
─────────────                         ─────────────────
orchestrator.py
  ├─ Stage R0 ──search queries──────► Claude API / DuckDuckGo
  │            ◄──search results──────
  │            ──HTTP requests───────► Company IR pages
  │            ◄──PDF downloads───────
  ├─ Stage 2  ──search queries──────► Claude API / DuckDuckGo
  │            ──HTTP requests───────► Third-party websites
  │            ◄──page content────────
  ├─ Stage 4  ──search queries──────► Claude API (if web enabled)
  │  (opt-in)  ◄──public profile data─
  └─ All stages──prompts + files────► Claude API
               ◄──generated analysis──

All storage is local. No data is sent to project authors.
```

---

## Contact

If you have questions about how this tool processes data, or if you are a data subject wishing to exercise your rights, please contact the user who ran the tool — the project authors do not have access to any processed data.

If you believe this tool's design raises privacy concerns, please open an issue on the project's GitHub repository.
