# Consistency Guards — Proposal & Requirements

## Roadmap (rev. 5.5)

| Phase | Status | Anchor |
|---|---|---|
| Phase 1-4 + 4.1.5 | done (commits referenced in `.ai-sessions.md`) | [Phase 4 plan](#phase-4--m1-структурный-json-для-stage-3--обновлённый-план) · [Phase 4.1.5 plan](#phase-415--3a-payload-persistence-next-concrete-change-after-phase-4) |
| Phase 4 calibration (rev. 5.3) | done — T33-T34 closed; T35-T37 decided as paused/blocked/recommended | [Phase 4 prod calibration findings](#phase-4-prod-calibration-findings-rev-53-2026-05-10) |
| Phase 4.5 | deferred (T35: superseded scope, при возврате — переоформить как «prose contradiction detector») | [Phase 4.5 — deterministic «no prose-only facts» check](#phase-45--deterministic-no-prose-only-facts-check) |
| Phase 4.6 | **paused/deferred per T48** (Robust completion mode) — N=1 + partial N=2 did not meet T42 «≥2/3 same T41 class» bar; do not start without stronger evidence | [Phase 4.6 — M1 для Stage 5](#phase-46--m1-для-stage-5-не-блокирует-phase-5) |
| Phase 5 PR-1 (Stage 8b annotation auto-patch) | done (commit `ef0d29e` + T44 fix `300abe2` + T47 microfix `5075c04`) | [Phase 5 — Stage 8b (auto-patch) — переработанный план](#phase-5--stage-8b-auto-patch--переработанный-план) |
| Phase 5 PR-2 (`m1_json_patch`) | **deferred per T48** — wait-for-observed-T20-safe-case; on 3 Phase 4 calib runs + Phase 4.6 N=1 + partial N=2 this case has not appeared | [T20 policy](#phase-5--stage-8b-auto-patch--переработанный-план) |
| Phase 6 | open | [Phase 6 — Stage 8c — без изменений после Phase 4](#phase-6--stage-8c--без-изменений-после-phase-4) |
| T48 e2e acceptance — N=1 (X5 Group) | **PASS (2026-05-11)** — pipeline reached final Playing-to-Win artifact; guards surfaced 5 medium findings, 0 blocks; see T49 | [T49 — X5 N=1 outcome](#t49--x5-n1-outcome-2026-05-11-and-follow-ups) |
| F1 — Stage 7 freshness check excludes downstream artifacts | **done (commit `1123ed8`, 2026-05-11)** — Sanity-check Report / Patch Diff / strategy file itself filtered out of source-material scan; 3 regression tests; verified on X5 workdir; pytest 312 passed | [T49 — X5 N=1 outcome](#t49--x5-n1-outcome-2026-05-11-and-follow-ups) |
| T48 e2e acceptance — N=2 (UserGate) | **PASS (2026-05-12)** — pipeline reached final Playing-to-Win artifact; 1 medium finding (ENTITY_001), 0 high, 0 blocks; F1 re-confirmed (no spurious freshness warnings) | [T50 — UserGate N=2 outcome](#t50--usergate-n2-outcome-2026-05-12-and-follow-ups) |
| **Calibration loop status** | **closed for current roadmap.** N=3 optional, not required. UNKNOWN_SPECIFICITY_001 promotion deferred indefinitely (not replicated on N=2). | [T50 — UserGate N=2 outcome](#t50--usergate-n2-outcome-2026-05-12-and-follow-ups) |
| F2 — Output contract / artifact hygiene docs | **done (commit `24c5fe1`, 2026-05-12)** — `docs/PIPELINE_OUTPUTS.md` defines canonical/intermediate/review/diagnostic/non-canonical outputs + robust-completion operator workflow; README naming bug fixed; no code changes | [T50 — UserGate N=2 outcome](#t50--usergate-n2-outcome-2026-05-12-and-follow-ups) |
| T51 — First normal-use production run (Точка Банк); Stage 4 hard-abort surfaced | **fixed via T2 (commit `27d9683`, 2026-05-12)** — optional Stage 4 failure now warns and continues to Stage 5/6 instead of `sys.exit(1)`; unblock run completed cleanly (0 guard findings across all stages). | [T51 — Точка Банк first production run](#t51--first-production-run-точка-банк-and-f3-recurring-defect-2026-05-12) |
| F3 — Strip LLM conversational wrappers from Stage 5/6 outputs | **done (2026-05-12)** — `strip_llm_conversational_wrappers()` in `core_support.py`, wired into Stage 5 + Stage 6 pre-disclaimer; 8 regression tests; one-off applied to all 6 saved canonical artifacts (X5/UserGate/Точка × Strategy/Facts) with `.pre_f3` backups. | [T51 — Точка Банк first production run](#t51--first-production-run-точка-банк-and-f3-recurring-defect-2026-05-12) |
| **Next priority** | continue normal use of the pipeline. No active code work. | [T51 — Точка Банк first production run](#t51--first-production-run-точка-банк-and-f3-recurring-defect-2026-05-12) |

**Дата:** 2026-05-11 (rev. 5.5 — **roadmap reset to Robust completion mode (T48)**: pivot from "expand deterministic validator surface" to "stabilize end-to-end completion with current guards". New deterministic guards only when **recurring + deterministic + low FP + blocks real user trust**; otherwise findings stay report/annotation-only. Phase 4.6 → paused/deferred (Phase 4.6 calibration итог: N=1 Точка Банк + partial N=2 МТС Банк дали по одному T41 candidate _разных классов_ — METHODOLOGY и NUMERIC unit-mix; recurring pattern не выявлен; OZON degenerated, исключён из выборки); Phase 5 PR-2 `m1_json_patch` → deferred until first observed T20-safe case; Stage 8b stays annotation-only by default; next priority = e2e pipeline completion. См. секцию «Robust completion mode / roadmap reset». Rev. 5.4 — Phase 4.6 calibration N=1 (Точка Банк): T41 distribution не достиг T42 порога, METHODOLOGY candidate подтверждён, requested +2 prod Stage 5 runs; side-finding (footnote numbering gap) закрыт T47 как opt-in регекс в `validate_citation_artifact`, активен только в Stage 8b pre/post. Rev. 5.3 — calibration notes после 3 prod-прогонов Phase 4.1.5 (OZON / МТС Банк / Точка Банк): M1 exact-only зафиксирован как design choice, Phase 4.5 откладывается с переформулировкой scope, Phase 4.6 gated by Stage 5 calib runs, Phase 5 — annotation/markdown-note-first. См. секцию «Phase 4 prod calibration findings (rev. 5.3)».)
**Контекст:** анализ артефакта `Runs/Точка Банк/Org Structure (Hypothesis) Точка Банк.md` выявил 8 классов внутренних нестыковок (двоение юр. лиц, сумма долей >100%, double-counting кругов, приписывание акционеру полномочий регулятора и пр.). Cессия Codex параллельно обнаружила тот же класс ошибки в Stage 6 (falsifier про отзыв лицензии «Т-Технологиями»). Текущий пайплайн содержит preflight self-check внутри `prompts/stage_6_strategy_generation.md` (это не отдельный LLM-критик, а silent-аудит внутри того же generation call — фактически реализация M3 в одной стадии), но ни структурного промежуточного представления, ни независимого ревью нет.

Этот документ фиксирует два самосогласованных варианта реализации защитных мер и рекомендацию.

---

## Robust completion mode / roadmap reset (T48, 2026-05-11)

После Phase 1-5 PR-1 и Phase 4.6 N=1 + partial N=2 калибровки проект
явно поворачивает от парадигмы «expand deterministic validator surface»
к парадигме **«stabilize end-to-end completion with current guards»**.
Это product-level решение, зафиксированное как persistent design feedback,
а не вывод из какого-либо отдельного нового finding.

**Мотивация (T48 rationale):**
- M1 findings почти не срабатывают в prod (3 Phase 4 calibration runs).
- PR-2 `m1_json_patch` не встретил ни одного observed T20-safe case на 3
  prod-прогонах + Phase 4.6 N=1 + partial N=2.
- Phase 4.6 (M1-for-Stage-5) рискует стать хрупкой доменной ямой:
  калибровка N=1 (Точка Банк) дала единственный METHODOLOGY candidate
  одного класса; partial N=2 (МТС Банк) — единственный NUMERIC unit-mix
  candidate другого класса. Это design-by-anecdote, не основа для
  retry-loop архитектуры.
- Review-only calibration необходима, но недостаточна; apply-mode полезен
  в узком scope (markdown_note annotation), но **расширять auto-fix
  surface опасно**.
- Каждая новая компания вскрывает новые domain-specific inconsistencies;
  гнаться за каждой новым validator'ом — runaway maintenance debt.
- Я (product owner) **предпочитаю иметь некоторый уровень ошибок при
  более устойчивой и основательной логике**, чем бесконечно подкручивать
  pipeline под особенности Claude или новых компаний.

### T48 design principles — adding new deterministic guards

Новый deterministic guard добавляется **только когда выполнены ВСЕ**:

1. **Recurring** — наблюдался в ≥2 prod-прогонах с одним и тем же
   классом нарушения.
2. **Deterministic** — проверка не требует LLM judgment (regex, schema,
   structural compare).
3. **Low false-positive** — откалиброван на prod artifacts; FP rate
   измерен явно.
4. **Blocks real user trust** — finding мог бы реально ввести читателя в
   заблуждение, не просто эстетический miss.

Дефолтная реакция на finding, который не проходит все 4 — **report /
banner / annotation** в Stage 8a/8b output. Это вытесняет любую неявную
посылку «каждый high/medium finding должен породить новый validator»;
такой посылки в этом документе больше нет.

### Hard gates that remain (no change to current code defaults)

Текущие defaults в коде уже соответствуют T48; список hard gates **не
расширяется**:

- **Schema/config failures** — rule pack parse, `settings.json`, etc.
- **Invalid generated JSON где JSON явно required by stage contract** —
  Stage 3a (`validate_stage_3_entities`), Stage 5a if/when wired.
- **Broken citation format / new citation regressions** —
  `validate_citation_artifact` в Stage 5 finishing; Stage 8b T44 pre/post
  diff-style regression check; T47 footnote numbering gap (Stage 8b only).
- **Patcher regressions** — Stage 8b T44 (citation diff) + T47 (numbering
  gap diff).
- **Explicit `--strict-consistency` flag opt-in** — пользователь явно
  переводит severity=high findings в blocking.

### Domain inconsistencies — report-only by default

Domain-specific inconsistencies (NUMERIC unit-mix, METHODOLOGY conflicts,
period mismatch, currency mismatch, inferred-without-marker, и пр.) —
**surfaced as Stage 8a findings + Stage 8b annotation в patched
markdown**, но **НЕ становятся hard gates by default**. Они блокируют
только при явном `--strict-consistency`.

### Roadmap effect (что меняется в плане)

- **Phase 4.6 (M1-for-Stage-5)** → **paused/deferred**. Не запускать
  имплементацию без stronger evidence: ≥2 prod runs surfacing one and
  the same deterministic-checkable T41 class with same recurring pattern.
  Текущая выборка (N=1 + partial N=2 разных классов) этому bar не
  соответствует. T39-T42 architectural plan остаётся как historical
  record.
- **Phase 5 PR-2 (`m1_json_patch`)** → **deferred until first observed
  T20-safe case in prod**. Это «duplicate entity row, fully unreferenced,
  JSON-resolvable» по определению T20. На 3 Phase 4 calibration runs +
  Phase 4.6 partial calibration такой случай не встречался ни разу.
  T20-T25 architectural записи остаются как historical record.
- **Stage 8b** — остаётся **annotation-only by default** (`--review-only`).
  `--apply-patches` для markdown-only annotation route остаётся explicit
  opt-in.
- **Rule-pack maintenance** — только для high-signal recurring issues
  (см. 4 критерия выше), не для каждого нового one-off observation из
  калибровки новой компании.

### Next recommended step

Прогнать full pipeline end-to-end на чистой компании с существующими
guards активными, до final artifact (`Strategy Confidence ... .md` /
final Playing-to-Win document). Acceptance: pipeline доходит до конца с
acceptable quality. Findings из этого прогона feed in rule-pack
maintenance под T48 principles, **не** в немедленное расширение
deterministic validator surface. После этого — открытый Phase 6 (Stage
8c evidence spot-check) рассматривается как следующий архитектурный шаг
по тем же критериям T48.

**T48 supersedes:**
- Финальный bullet T37 «Phase 5 — следующий шаг (рекомендован)» и
  «Phase 4.6 — заблокирован до Stage 5 calib runs» — заменены на «Phase 5
  PR-1 done; Phase 5 PR-2 deferred; Phase 4.6 paused; next priority = e2e
  completion».
- Acceptance bullet в T36 «Phase 4.6 запускается after N=3 if ≥2/3 same
  T41 class» — порог поднят до «recurring + deterministic + low FP +
  blocks trust» (4 критерия).
- Implicit предположение «каждый high/medium finding должен породить
  новый validator», встречавшееся в Phase 1-3 framing — заменено на
  «report-only by default».

Эти отдельные T-теги (T36, T37, T20 policy, etc.) остаются в документе
как **historical record архитектурного плана**. Top-level приоритет для
следующей сессии — **end-to-end pipeline completion, not new guard
development**.

---

## T49 — X5 N=1 outcome (2026-05-11) and follow-ups

**Verdict: T48 PASS.** Первый clean end-to-end run на X5 Group дошёл до
финального Playing-to-Win артефакта (`Strategy (Hypothesis) X5 Group.md`,
766 строк, 92 KB). Stage 1→2→3→5→6→7→8 завершились без spurious блокировок;
все 5 surfaced findings — medium (0 high), routed как review-only patch
diffs / sanity reports. Stage 4 disabled by args (не блок).

**Artifact:** `Runs/X5 Group/` — сохранён как **N=1 calibration record,
NOT как regression fixture** (per user Q3 decision: fixtures фиксировать
только после N=2/N=3, чтобы не закрепить случайности одного документа).

### N=1 findings inventory

| # | Stage | Rule | Severity | Source | Класс (по T48 4 criteria) |
|---|---|---|---|---|---|
| 1 | 3 | NUMERIC_001 | medium | m1_validator | shareholders sum 59.29% != 100% (disclaimer present, non-blocking) — корректное поведение, но patcher route выдал `quote anchor not located` → no-op (см. D1) |
| 2 | 6 | NUMERIC_001 | medium | llm | range-target «₽4,6–4,7 трлн» без «от A к Y к {year}» framing — корректный recurring finding |
| 3 | 6 | NUMERIC_001 | medium | llm | range-target «9 000–10 000 к 2028» (11% spread) — корректный recurring finding |
| 4 | 6 | UNKNOWN_SPECIFICITY_001 | medium | llm | «P&L Чижика не раскрыт» (Unknowns) vs «ROI до +50%» (substantive) без [INFERRED] — high signal/noise |
| 5 | 6 | UNKNOWN_SPECIFICITY_001 | medium | llm | «Кто несёт расходы на кешбэк — неизвестно» vs definite claim о субсидии X5 — high signal/noise |

**Side observations (not guard findings):**
- Stage 5 citation-repair retry сработал по дизайну (20 validation issues
  → retry с расширенным source-set → success). Latency ~14 min на Stage 5
  на 23 источниках — операционное наблюдение, под rule-pack maintenance
  не подпадает.
- Stage 7 freshness warning «Strategy file is older than newest source
  material» — **false positive** от downstream artefacts (Sanity Report,
  Patch Diff пишутся **после** Strategy.md → их mtime новее). См. F1.

### F1 — Freshness check noise reduction (done, 2026-05-11)

**Status:** **done.** [stages.py:3183-3214](../stages.py) — Stage 7
freshness guard теперь пропускает downstream pipeline artefacts при
сканировании source materials:
- strategy file itself (`src == strategy_path`);
- `* Sanity-check Report.md` (suffix match);
- `* Patch Diff.md` (suffix match).

`Analytics/` (Strategy Confidence + Facts and Figures) и `_processing/`
уже исключались через `collect_materials(... exclude_dirs={DIR_ANALYTICS})`
+ default skip в `collect_materials`.

**Tests:** 3 регрессии в `tests/test_coverage_expansion.py`:
- `test_stage7_freshness_ignores_sanity_report` — sanity report
  newer than strategy → no warning.
- `test_stage7_freshness_ignores_patch_diff` — patch diff newer
  than strategy → no warning.
- `test_stage7_freshness_still_warns_when_real_source_newer_than_downstream` —
  real source newer than strategy → warning fires AND names the
  real source (`src.md`), not the downstream artifact.

Существующий positive-case тест (`test_stage7_warns_when_strategy_older_than_materials`)
сохранён без изменений. Pytest: 312 passed (было 309 до F1).

**Acceptance:** прогон Stage 7 на сохранённом X5 workdir
(`Runs/X5 Group/`) с фиксом — warning suppressed.

**Rationale:** deterministic FP warning от собственных downstream
выходов pipeline (Sanity Report + Patch Diff пишутся после Strategy.md
в Stage 8a/8b), не от реальных stale materials. Noise reduction под
T48 principles.

**Что осталось вне scope (intentionally):** не трогаем сам алгоритм
freshness check; не reorder pipeline stages; не добавляем severity
levels.

### D1 — M1 findings need structural locator for Stage 8b annotation (deferred)

**Status:** **deferred maintenance** (per user Q1 decision) — backlog,
реализовывать только если повторится на N=2/N=3 ИЛИ если планируется
`--apply-patches` в проде для m1_validator findings.

**Defect:** M1 validator findings format (Stage 3, see X5 Org Structure
finding #1) не содержит literal quote anchor, который Stage 8b patcher
может найти в markdown артефакте. Результат — `m1_markdown_note` route
возвращает `quote anchor not located` → no-op patch. Сейчас безвредно в
`--review-only` (поведение по умолчанию), но в `--apply-patches` режиме
silently сгенерирует no-op annotation вместо вставки у соответствующей
table-row / shareholder-record.

**Возможные решения (для будущей реализации):**
1. M1 validator эмиттит structural locator (e.g. `{"table": "shareholders",
   "row_field": "share_pct_sum"}`) вместо/в дополнение к literal quote.
2. Stage 8b patcher принимает structural locator как fallback после
   failed literal-quote lookup.
3. Renderer 3b sanity report добавляет stable anchor comments
   (`<!-- M1_ANCHOR: shareholders_sum -->`) у соответствующих позиций, и
   patcher использует их.

**Acceptance bar для подъёма из backlog:** наблюдение того же класса
на N=2 prod e2e run ИЛИ explicit plan включить `--apply-patches` для
m1 findings в проде.

### Pending decisions (require more data)

- **UNKNOWN_SPECIFICITY_001 promotion to HIGH severity** — N=1 на X5
  показал 2 крепких contradiction-findings (P&L Чижика, кешбэк payer).
  Это near-universal LLM failure mode на длинных strategy docs. Решение
  по promotion отложено до N=2/N=3 (per user priority list).
- **NUMERIC_001 range-target detector** — после N=2/N=3 рассмотреть, нет
  ли смысла предфильтра regex'ом по range-numeric + отсутствию framing
  фразы, чтобы сэкономить LLM-вызовы на части кейсов. Сейчас не actionable.

### Priority order (per user, post-T49)

1. ~~**F1** — freshness false-warning fix~~ **done (commit `1123ed8`, 2026-05-11)**.
2. **D1** — записан как deferred backlog; не реализовывать без триггера.
3. ~~**N=2 clean e2e run** на другой компании~~ **done (UserGate, 2026-05-12, see T50)**.
4. ~~После N=2/N=3 — решение по UNKNOWN_SPECIFICITY_001 → HIGH promotion~~ **decided: deferred indefinitely (см. T50)**.

---

## T50 — UserGate N=2 outcome (2026-05-12) and follow-ups

**Verdict: T48 PASS (N=2 confirmed).** Второй clean end-to-end run на
UserGate (российский NGFW-вендор, network security — cross-domain
относительно X5/retail) дошёл до финального Playing-to-Win артефакта
(`Strategy (Hypothesis) UserGate.md`, 411 строк, 39 KB). Stage
3 → 5 → 6 → 7 → 8 завершились. **F1 re-confirmed:** 0 spurious freshness
warnings в processing.log.

Запуск: `--from-stage 3 --skip-research` (Materials/ переиспользованы из
April pre-T48 run; downstream stages пересобраны под current guards).
Pre-T48 артефакты сохранены в `Runs/UserGate/.archive_pre_t48/`.

### N=2 findings inventory

| # | Stage | Rule | Severity | Source | Subject |
|---|---|---|---|---|---|
| 1 | 6 | `ENTITY_001` | medium | llm | Disambiguation inconsistency: «Чистая маржа ~55%» / выручка / рост без указания юрлица (ООО «Юзергейт» vs группа с «Катунь Электроника»), при том что в **той же таблице** есть явная оговорка про штат «600+ относится ко всей группе... разные юрлица» — внутренний double standard в одном metrics block'е |

**Stage 3 (Org Structure):** 0 findings от M1 validator, 0 от Stage 8a
cleanroom (UserGate имеет cleaner shareholder data, чем X5).
**Stage 6 Stage 8a M5-light regex:** 0 issues (как и у X5 N=1).
**Stage 8b:** 1 routable patch (`llm_suggested_patch` route, review-only).

### Cross-run comparison (N=1 X5 + N=2 UserGate)

| Класс | X5 (N=1) | UserGate (N=2) | Recurring? |
|---|---|---|---|
| `NUMERIC_001` range-as-anchor (Stage 6 LLM) | 2 | 0 | **inconclusive** |
| `UNKNOWN_SPECIFICITY_001` (Stage 6 LLM) | 2 | 0 | **не replicated на N=2 — promotion deferred indefinitely** |
| `ENTITY_001` entity disambiguation (Stage 6 LLM) | 0 | 1 | **новый класс на N=2 — watch-list, не recurring** |
| `NUMERIC_001` sum check (Stage 3 M1) | 1 (disclaimer non-blocking) | 0 | corpus-зависимый |
| Citation-repair retry (Stage 5/6 infra) | 1× (Stage 5) | 2× (Stage 5 + Stage 6) | infrastructure self-heal — НЕ guard rule; operational reliability signal |

### Decisions (per user, 2026-05-12)

- **`UNKNOWN_SPECIFICITY_001` stays MEDIUM.** Promotion to HIGH **deferred
  indefinitely / until future evidence**. На N=2 не replicated; criterion
  не усложняем (отказ от «N≥2 с independent Unknown blocks» — over-engineering
  до данных).
- **`ENTITY_001` UserGate case → watch-list.** Single observation, no
  maintenance action. Правило в rule-pack уже существует с Phase 1; никаких
  изменений не нужно.
- **Citation-repair retry — operational reliability signal, не guard
  expansion trigger.** На обоих корпусах Stage 5/6 initial draft требовал
  retry. Self-heal работает; under T48 в rule-pack maintenance не входит.
- **Mystery `Strategy {company}.md` (без «(Hypothesis)» prefix) → backlog
  low-priority investigation.** Источник найден: README:49 документировал
  это имя как canonical (doc bug). Fix README в составе F2; mystery file
  как side observation — investigation backlog.
- **N=3 optional; not required for current roadmap decision.**
  Calibration loop closed.

### F2 — Output contract / artifact hygiene docs (done, 2026-05-12)

**Status:** **done.** [docs/PIPELINE_OUTPUTS.md](PIPELINE_OUTPUTS.md) —
новый operator-facing reference. Структура:

1. **Canonical final outputs** — только `Strategy (Hypothesis) {company}.md` +
   `Analytics/Strategy Confidence {company}.{md,json}`.
2. **Stage-specific canonical intermediates** — `Org Structure (Hypothesis)`,
   `Facts and Figures.md`, `sources.json`.
3. **Review / guard outputs** — `* Sanity-check Report.md`, `* Patch Diff.md`
   (review-aid; не блокируют, не правят canonical без `--apply-patches`).
4. **Intermediate / diagnostic** — всё в `_processing/`:
   `processing.log`, `run_args.json`, `run_manifest.json`,
   `completed_stages.json`, `stage_N_*.json`, `*_initial_draft.md`,
   `stage_3_failed_attempts/`, `stage_8a_cache/`.
5. **Source materials** — `Materials/IR Research/`, `Materials/Articles/` —
   вход, не выход.
6. **Non-canonical / suspicious** — любой `Strategy {company}.md` без
   «(Hypothesis)» prefix; любой root-level `.md` не из списков выше.

Plus operator workflow для robust-completion (когда использовать
`--strict-consistency`, `--apply-patches`, `--from-stage`, `--skip-research`)
+ artifact hygiene rules.

**Side fix:** README.md naming bug — Project Layout документировал
`Strategy {Company}.md` как canonical output (без «(Hypothesis)»); код
пишет `Strategy (Hypothesis) {Company}.md`. README обновлён; добавлены
references на новый PIPELINE_OUTPUTS.md и канонические review-артефакты.

**Что НЕ сделано (intentional per user step 5):**
- Warning при non-canonical `Strategy {company}.md` в коде.
- Cleanup-command (`--cleanup-non-canonical`).
- Auto-move strayed diagnostics.
- Output-manifest JSON со списком canonical outputs per-run.

Все четыре — потенциальные follow-ups, **doc-only contract пока**.

### Backlog (post-T50)

- **D1** — m1_validator findings → structural locator for Stage 8b patcher.
  Deferred maintenance (см. T49 секцию).
- **T1 (Stage 4 profile validator/prompt)** — open. Validator hard-codes English
  H3 headings; ru-corpus profiles may fail due to translated headings or
  conversational prefixes. Saved drafts not persisted as diagnostics (unlike
  Stage 5/6). Не чинить вслепую; если повторится — сначала добавить
  `_processing/stage_4_*_initial_draft.md` diagnostic dumps, потом
  смотреть на содержимое.
- **Mystery `Strategy UserGate.md` investigation** — low priority.
  Possible explanations: legacy file pre-(Hypothesis)-rename, user copy
  following old README, manual rename. Pipeline такой файл не создаёт
  (verified: `grep f"Strategy ` shows only `Strategy (Hypothesis) {company}.md`
  и `Strategy Confidence {company}.md`). Не блокирует; разбор в отдельной
  сессии при желании.
- **F2-followups (deferred):** runtime enforcement правил output contract'а
  (см. F2 «Что НЕ сделано»).

---

## T51 — First production run (Точка Банк) and F3 recurring defect (2026-05-12)

**Context:** First **normal-use** pipeline run after T48/F1/F2 stabilization.
Точка Банк — цифровой банк МСБ, third domain (банковский) after retail (X5)
and cybersecurity (UserGate).

### Verdict — T48 PASS, with two issues surfaced

**Issue 1 (T2 — Stage 4 optional failure):** Original run was invoked
with `--enable-stage-4`. Stage 4 profile validator (hard-coded English
H3 headings) rejected all 3 generated profiles → orchestrator
`sys.exit(1)` → entire pipeline aborted before Stage 5. **Direct
violation of T48 robust-completion** — optional stage failure should
not lose the operator the final Strategy artifact.

**Fix (commit `27d9683`):** orchestrator's Stage 4 hard-abort replaced
with a `logger.warning(...)`; Stage 4 not marked complete (next run can
retry profiles). Regression test mocks Stages 4-7 on orchestrator
module, runs `main()` with `from_stage=4` and Stage 4 returning None,
asserts Stage 5/6/7 still run and Stage 4 stays out of completed_stages.

**Unblock run** (`--from-stage 5 --skip-research`, without
`--enable-stage-4`): pipeline ran cleanly, 0 findings of any severity
across Stage 3 (M1 + cleanroom), Stage 5 M5-light regex, Stage 6
cleanroom. First time across N=1 (X5) / N=2 (UserGate) / N=3 (Точка)
where Stage 5 AND Stage 6 completed without citation-repair retry.

**Issue 2 (F3 — LLM conversational wrappers):** Reading canonical
Strategy + Facts and Figures artifacts head/tail revealed that
**Claude emits conversational preamble/postscript narration around the
markdown body** which is currently saved verbatim to canonical
artifacts:

| Run | Leading wrapper | Trailing wrapper |
|---|---|---|
| X5 Strategy | «Генерирую полный стратегический документ ... Пишу полный стратегический документ ...» | _clean_ |
| X5 Facts | «I'll read all 23 source files...» + outer ```` ```markdown ``` ```` fence | stranded `` ``` `` closing fence |
| UserGate Strategy | «I'll read all the source files in parallel ... I've now read all 13 source files. Let me verify ...» | _clean_ |
| UserGate Facts | preamble (not analyzed in detail) | _clean_ (per quick scan) |
| Точка Strategy | «Читаю все исходные файлы ... Напишу файл напрямую. Для записи файла требуется ваше разрешение. Вот полный стратегический документ — пожалуйста, одобрите запись или я выведу его в чат:» | «Документ готов. Одобрите запись файла в `Runs/Точка Банк/...`, и он будет сохранён. Структура: ...» |
| Точка Facts | «Читаю все исходные файлы параллельно. Все файлы прочитаны. Составляю итоговый документ ...» | _clean_ |

**N=3 incidence: 100% on leading, ~33% on trailing, ~17% on outer
markdown fence. Passes T48 4 criteria** (recurring + deterministic
+ low FP + blocks user trust):
- **Recurring:** 6/6 canonical artifacts across 3 runs had leading
  conversational wrapper.
- **Deterministic:** structural — everything before first `# ` H1 (or
  inside outer ```` ``` ```` fence) is junk preamble; trailing
  paragraphs containing self-referential file-write narration
  («одобрите запись» / «approve writing») are conversational closers.
- **Low FP:** narrow keyword set targets specifically the LLM
  self-narration about saving the file — not legitimate business
  vocabulary like «разрешение регулятора» or «одобрение акционеров»
  (tested explicitly).
- **Blocks trust:** Точка trailing literally asks the operator for
  permission to save the file — visible AI artifact in a canonical
  deliverable.

### F3 — Strip LLM conversational wrappers (done, 2026-05-12)

**Approach (per user direction):** **output post-processing** (artifact
hygiene, like F1/F2), NOT a new M5-light regex rule, NOT a new Sanity
Report finding class.

**Implementation:**
- New helper `strip_llm_conversational_wrappers(text)` in
  [core_support.py](../core_support.py). Four sub-passes (applied in order):
  1. `_llm_wrapper_strip_leading_preamble` — discard everything before
     the first `# ` H1 line or opening ```` ```markdown ``` ```` fence.
  2. `_llm_wrapper_unwrap_outer_fence` — if the document is wrapped in
     ```` ```markdown ... ``` ```` fences (opening at line 1,
     closing at last line), unwrap.
  3. `_llm_wrapper_strip_trailing` — walk from end, strip trailing
     HR separators, stranded closing fences, and paragraphs that
     contain narrow file-write keywords («одобрите запись»,
     «approve writing», `save the file`, etc.) AND no markdown
     structure. Italic single-line closing notes are preserved
     (treated as structural).
  4. `_llm_wrapper_strip_orphan_opening_fence` — if step 3 stripped a
     stranded closing fence and left the document opening with an
     orphan ```` ```markdown ``` ```` opener (no other fence anywhere
     after it), drop the orphan opener too. Conservative: if any later
     line starts with ```` ``` ````, the opener is preserved to avoid
     destroying legitimate inner code blocks.
- Wired into Stage 5 ([stages.py:3094](../stages.py)) and Stage 6
  ([stages.py:3162](../stages.py)) immediately after citation
  validation, before disclaimer prepending. Stage 3 (Org Structure,
  no observed wrappers) and Stage 4 (out of scope) untouched.
- **Safe-by-default:** if no H1 / fence opener is found, input
  returned unchanged (won't destroy malformed-but-valid markdown).

**Tests (10 new in `tests/test_coverage_expansion.py`):**
- `test_strip_wrappers_ru_leading_preamble_with_permission_request`
- `test_strip_wrappers_en_leading_preamble_with_here_is_the_document`
- `test_strip_wrappers_outer_markdown_code_fence`
- `test_strip_wrappers_clean_document_unchanged`
- `test_strip_wrappers_trailing_permission_note_removed`
- `test_strip_wrappers_preserves_legitimate_business_use_of_keywords`
  (false-positive guardrail: «разрешение регулятора»,
  «одобрения акционерами» must NOT be stripped)
- `test_strip_wrappers_outer_fence_plus_trailing_permission_note`
  (edge case: outer fence + trailing note → both stripped including
  orphan opening fence)
- `test_strip_wrappers_preserves_inner_code_block_when_outer_unbalanced`
  (conservative guardrail: inner ```` ```python ```` block must be
  preserved even if outer fence looks unbalanced after trailing strip)
- `test_strip_wrappers_stranded_closing_fence_only`
- `test_strip_wrappers_empty_and_no_h1_safe`

pytest **323 passed** (was 313 baseline + 10 F3 tests).

**One-off cleanup of all 6 saved canonical artifacts:**
applied helper in-place; pre-F3 versions saved as `.pre_f3` backups
next to each cleaned file. Removed total: ~3,300 chars of
conversational noise across X5/UserGate/Точка Strategy + Facts
files. Verified heads/tails post-cleanup — all artifacts now start
directly with `# ...` H1 (after disclaimer) and end with the last
legitimate content / italic closing note.

### Status of recurring observations after T51

- **F3 conversational wrappers — fixed.** Recurring pattern resolved
  at source (Stage 5/6 post-processing) and retroactively in saved
  artifacts. Not a new rule-pack class; doesn't expand guard surface.
- **Citation-repair retry behaviour** — operational reliability
  metric only. N=3 sample shows variance (X5: Stage 5 retry once;
  UserGate: Stage 5+6 retries; Точка: 0 retries). Не actionable.
- **T2 Stage 4 hard-abort** — fixed. Not a new guard, just a contract
  correction (optional stage must not abort core pipeline).

---

## Общий каталог мер

Меры пронумерованы как в обсуждении (M1–M7 — для inline-стадий, Stage 8 — отдельная).

> ⓘ **Implementation paths в этой и следующей таблице — это начальный
> черновик rev. 1.** К моменту реализации они изменились. Текущие пути:
> Stage 8a + M5-light живут в `stages_review.py` (не `stages.py` /
> `core_support.py`); review-функция называется `run_consistency_review`
> + `lint_artifact_with_patterns`, не `review_artifact(..., mode=)`.
> Полное описание актуальной архитектуры — в секциях «Refinements after
> Phase 1+2 implementation» (rev. 3) и «Refinements after Phase 3
> implementation» (rev. 4) внизу документа, плюс `docs/STAGE_CONTRACTS.md`
> § Stage 8a.

| ID | Мера | Тип | Где живёт |
|---|---|---|---|
| M1 | Structured intermediate JSON + детерминированный валидатор. **Детерминированность entity-resolution требует строгой схемы** (`entity_id`, `legal_name`, `aliases[]`, `entity_type`) и сравнения alias-sets в валидаторе — иначе LLM создаст дубликаты уже на этапе JSON. **Правило `no prose-only facts`:** 3b/5b не должны вводить в markdown сущности, цифры, доли или даты, которых нет в валидированном JSON. Пост-проверка: парсер markdown извлекает имена/числа/проценты и сверяет, что каждое присутствует в JSON; иначе fail. Иначе 3b может снова нагенерить противоречие на этапе рендеринга, обходя валидатор. | Архитектурная | Внутри стадии (3a → валидатор → 3b → markdown-vs-json check) |
| M2 | Inline self-critique pass — второй LLM-вызов в той же стадии. Отличается от текущего silent self-check в Stage 6 prompt тем, что это отдельный вызов с фокусом только на критике. | LLM | Внутри стадии |
| M3 | Guard-rails в промпте (явные запреты по классам ошибок). Уже частично реализован для Stage 6. | Prompt | `prompts/stage_*.md` |
| M4 | Few-shot anti-patterns (примеры WRONG/RIGHT/WHY) в промпте | Prompt | `prompts/stage_*.md` |
| M5 | Regex/numeric post-lint финального markdown (authority-pattern lint, forbidden phrases, sum-check) | Детерминированная | `core_support.py` |
| M6 | Глоссарий полномочий (ЦБ ↔ акционер ↔ менеджмент ↔ аналитик) | Артефакт | `prompts/_glossary_authorities.md` |
| M7 | Скоуп — на какие стадии распространять M1–M6 | Решение | — |
| **Stage 8a** | **Internal Consistency Review** — cleanroom LLM-вызов: только финальный markdown + rule pack + глоссарий M6. Без источников. Ловит внутренние противоречия, нарушения полномочий, double-counting. | Новая функция | `review_artifact(stage_id, path, rule_pack, mode="internal")` в `stages.py` |
| **Stage 8b** | **Patch pass** поверх confirmed issues. По умолчанию `--review-only` (патч не применяется). После применения патча **обязательно повторно прогоняется**: citation validation, markdown validation, и для Stage 3/5 — соответствующий M1-валидатор. Иначе патч может починить смысл, но сломать сноски/таблицы. | Новая функция | `patch_artifact(path, issues, mode)` + re-validation hooks |
| **Stage 8c** | **Evidence Spot-check** — отдельный режим Stage 8 для high-risk claims (severity=high + правило с `requires_source_check`). **Извлечение snippets детерминированное:** парсер footnotes (уже есть в `validate_citation_artifact`) для каждого высокорискового claim открывает `source_file`, берёт строки/страницы из citation (±N строк контекста, конфигурируется), и подаёт ревьюеру **только этот фрагмент**, не весь источник. Это явное архитектурное ограничение — не «дать LLM все материалы». Ловит «источник реально это подтверждает?». Дополняет 8a, не заменяет. | Новая функция | `review_artifact(..., mode="evidence")` + `extract_citation_snippets()` |

**Архитектурное замечание.** Stage 8 реализуется не как «одна стадия в конце пайплайна», а как переиспользуемая функция `review_artifact(stage_id, path, rule_pack, mode)`, вызываемая из orchestrator после нужных стадий (3, 5, 6 — в выбранной комбинации). Кэш-ключ: `hash(document + rule_pack_version + glossary_version + review_prompt_version + mode)`. Это позволяет переиспользовать ревью при идентичных входах и не ломать нумерацию основных стадий. _(Реализованное API чуть отличается: `run_consistency_review(...)` оборачивает `review_artifact(...)` + M5-light regex linter; см. rev. 3/4 refinements.)_

Конфликты ролей и нюансы:
- **M2 vs Stage 8** — оба делают LLM-проверку готового артефакта. При выборе Stage 8 M2 становится избыточным.
- **M5 vs M1** — M5 поглощается M1 **только для тех стадий, где есть M1**. Stage 6 не получает M1 (там нет структурируемых сущностей в том же смысле, что в Stage 3/5), поэтому лёгкий M5 для Stage 6 (authority regex / forbidden patterns / suspicious phrases) остаётся полезен даже в варианте B.
- **M6 vs Stage 8 cleanroom glossary** — это один и тот же артефакт, используется в двух местах.
- **Cleanroom (8a) vs Evidence-aware (8c)** — 8a без источников ловит внутреннюю логику и полномочия, но не «соответствует ли утверждение источнику». 8c — отдельный режим с доступом к footnotes + snippets, применяется выборочно (только high-risk claims).

---

## Вариант A — «Inline-усиление»

**Философия:** удержать всё внутри существующих стадий; никакой новой стадии, никаких структурных рефакторингов; быстро, дёшево, обратимо.

### Состав

| ID | Что входит |
|---|---|
| **M3** | Guard-rails в промптах Stage 3, 5, 6: явный запрет на (1) приписывание полномочий не тому субъекту; (2) суммы долей, не сходящиеся к 100% без оговорки; (3) double-counting кругов/категорий; (4) утверждение конкретики о сущностях, помеченных «не раскрыт»; (5) смешение брендового и лицензированного юр. лица. |
| **M4** | Few-shot: 3–4 пары WRONG/RIGHT/WHY непосредственно в каждом из stage_3/5/6 промптов. Один из примеров — кейс с «отзывом лицензии акционером». |
| **M2** | Один дополнительный LLM-вызов в конце Stage 3, 5, 6: критик читает артефакт со встроенным чек-листом, возвращает список нестыковок; если нестыковки существенные — третий вызов на ревизию. |
| **M5** | Детерминированный пост-линт: регекс-парсинг таблиц долей в Stage 3/5 → сверка суммы; поиск пар «не раскрыт» + конкретика в одном блоке; warning-блок добавляется в начало артефакта. |
| **M6** | Глоссарий полномочий — отдельный markdown-файл, инклюдится в Stage 3, 5, 6 промпты через подстановку. |
| **M7-A** | Скоуп: Stage 3 + Stage 5 + Stage 6 (все три — в inline-режиме). |

### Что НЕ входит

- M1 (structured JSON + валидатор) — нет.
- Stage 8 — нет.
- Аудит-трейл (отдельный файл с issues и diff) — нет.

### Trade-offs

**Плюсы:**
- Реализация — только промпты + одна функция-линтер + по одному вызову на стадию. Оценка: 1.5–2 дня работы.
- Не трогает архитектуру стадий, легко откатить.
- Inline-аудит, добавленный Codex в Stage 6, естественно согласуется с этим вариантом (это уже M3 + preflight self-check в одном месте, не M2 — отдельного критика-вызова там нет).

**Минусы:**
- M2 — self-critique в том же контексте; известно, что слабее независимого ревью (модель рационализирует свои же тезисы).
- Нет аудит-трейла: пользователь не видит, что именно поправил критик и по какому правилу.
- Цифровая консистентность держится на регексе по markdown — хрупко (форматирование таблиц меняется, регекс ломается молча).
- Правила M3 размазаны по трём промптам — поддерживаются параллельно, расходятся со временем.

---

## Вариант B — «Structured pipeline + cleanroom review»

**Философия:** для критичных фактологических артефактов (Stage 3 и 5) доверяем не прозе, а типизированному промежуточному представлению с детерминированным валидатором. Сверху — независимое cleanroom-ревью как отдельная стадия, переиспользуемая для 3/5/6.

> ⓘ **Таблица состава ниже — план rev. 1.** Phase 1–3 уже реализованы;
> актуальные пути модулей, имена функций и фазовая последовательность —
> в секциях «Refinements» внизу документа.

### Состав

| ID | Что входит |
|---|---|
| **M1** | Stage 3 и Stage 5 разбиваются на 3a/5a (LLM → JSON по схеме: shareholders, executives, circles, events, facts, figures с обязательными полями `entity_id`, `legal_name`, `aliases[]`, `entity_type`, `evidence_quote`, `source_file`) → детерминированный валидатор (`validate_stage_3_entities`, `validate_stage_5_facts`), включая alias-set comparison для entity-resolution → 3b/5b (LLM рендерит markdown из валидированного JSON + блок Sanity-check с warnings). |
| **M3** | Guard-rails в промпт. Те же, что в варианте A. |
| **M4** | Few-shot anti-patterns. Те же, что в A. |
| **M5 (light, Stage 6 only)** | Лёгкий regex-lint для Stage 6: authority patterns («акционер … отзовёт лицензию», «инвестор … ликвидирует»), forbidden phrases, suspicious quantifiers рядом с «не раскрыто». Не покрывает Stage 3/5 (там работает M1). |
| **M6** | Глоссарий полномочий как переиспользуемый артефакт. |
| **Stage 8a** | `review_artifact(stage_id, path, rule_pack, mode="internal")`, вызывается из orchestrator после Stage 3, 5, 6. Cleanroom: только финальный markdown + rule pack + глоссарий M6, без источников. На выход — JSON: `[{rule_id, severity: high|medium|low, quote, issue, suggested_fix}]`. Issue без точной цитаты из документа автоматически отбрасывается (защита от галлюцинаций ревьюера). Артефакт: `<Stage> Sanity-check Report.md`. |
| **Stage 8b** | `patch_artifact(path, issues, mode)`. Флаги: `--review-only` (default), `--auto-patch` (только `severity: high`), `--auto-patch-all`. **После применения патча обязательны:** повторная citation validation, markdown validation, и для Stage 3/5 — повторный M1-валидатор. Артефакт: патченный документ + `<Stage> Patch Diff.md` + протокол post-patch валидации. |
| **Stage 8c** | `review_artifact(..., mode="evidence")` — выборочный evidence spot-check. Запускается только для high-severity issues, у которых правило помечено `requires_source_check`. На вход: документ + footnotes + короткие snippets из source-файлов. Дополняет 8a, не заменяет. |
| **M7-B** | Скоуп: M1 — Stage 3 + Stage 5. M5-light — Stage 6. Stage 8a — Stage 3 + Stage 5 + Stage 6. Stage 8c — выборочно. Stage 8b — поверх любого из них при включённом флаге. |

### Что НЕ входит

- M2 — поглощено Stage 8a (роли совпадают, Stage 8a строже).
- Существующий silent self-check в `prompts/stage_6_strategy_generation.md` (preflight в том же call) **остаётся** как дешёвый фильтр перед Stage 8a; не считается M2.

### Trade-offs

**Плюсы:**
- Часть цифровой консистентности (суммы, проверка таблиц, диапазоны) гарантируется детерминированно. Entity-resolution становится **проверяемым** через alias-schema и сравнение alias-sets — не «надеемся, что LLM не дублирует», а «валидатор отлавливает дубликаты, если они появились».
- Stage 8 даёт независимый взгляд + аудит-трейл + контроль пользователя над патчем (default `--review-only`).
- Stage 8 — переиспользуемый модуль; добавление новых стадий или новых правил не требует трогать промпты основных стадий.
- Глоссарий M6 имеет два потребителя (промпты + Stage 8) — один источник правды.
- Reproduce-friendly: cleanroom-ревью кэшируется отдельно от стадии-источника, можно перепрогонять только ревью при изменении правил.

**Минусы:**
- Реализация серьёзнее. Оценка: 5–7 дней работы.
  - Рефакторинг Stage 3 и Stage 5 на 3a/3b (новые промпты, схемы JSON, валидаторы).
  - Новый stage_8 (review + patch), обвязка в `orchestrator.py`, новые CLI-флаги.
  - Rule packs для трёх стадий.
- Структурная стоимость: ещё две стадии в зависимостях, ещё два кэшируемых артефакта.
- Риск over-revision (Stage 8b): даже с `--review-only` default — если включить `--auto-patch`, документ может постепенно деградировать в безопасные формулировки. Митигируется требованием цитаты + severity-фильтром, но риск остаётся.
- 3b-рендеринг из JSON может звучать суше, чем сейчас — модель ограничена структурой. Может потребоваться итерация над промптом 3b.

---

## Сводная сравнительная таблица

| Критерий | Вариант A | Вариант B |
|---|---|---|
| Класс ошибки «приписывание полномочий» (отзыв лицензии акционером) | Ловится M3+M4+M2 | Ловится M3+M4+Stage 8a+M5-light+глоссарий |
| Сумма долей >100% | Регекс M5 (хрупко) | Детерминированно через M1 (Stage 3/5) |
| Двоение юр. лиц (Catalytic People ↔ Invest Finance) | M2 (если заметит) | M1 — детерминированно **при условии** строгой alias-schema; Stage 8a — как страховка |
| Double-counting кругов | M2 (если заметит) | M1 детерминированно |
| Конкретика рядом с «не раскрыт» | M5 регекс | Stage 8a правило + M5-light для Stage 6 |
| «Источник реально подтверждает claim?» | Нет | Stage 8c (выборочно для high-severity) |
| Аудит-трейл (что поправили и почему) | Нет | Да (`Sanity-check Report` + `Patch Diff` + post-patch validation log) |
| Контроль пользователя над патчем | Нет (патч молчаливый) | Да (`--review-only` default) |
| Стоимость per-run (доп. LLM-вызовы) | 1–2 на стадию | Stage 3/5: +1 LLM call each (split render); Stage 6: без изменений; Stage 8a: +1 review per артефакт; Stage 8b: +1 patch только при включённом флаге; Stage 8c: +1 для high-risk claims |
| Стоимость реализации | 1.5–2 дня | 5–7 дней (фазируется, см. ниже) |
| Обратимость | Высокая (только промпты + один линтер) | Средняя (новые функции в orchestrator, JSON-схемы); Stage 8 как функция, а не stage — обратимее, чем казалось |
| Применимость к Stage 5/6 | Через копипасту правил | Из коробки (один rule pack на стадию, `review_artifact` переиспользуется) |

---

## Implementation details (общие для варианта B)

### Rule pack taxonomy

Каждое правило имеет префикс по классу:

- `AUTHORITY_*` — приписывание полномочий не тому субъекту (акционер ↔ регулятор ↔ менеджмент ↔ аналитик).
- `ENTITY_*` — entity-resolution: путаница юр. лиц, схлопывание разных сущностей, потеря отдельности бренд/лицензиар.
- `NUMERIC_*` — суммы, доли, проценты, согласованность таблиц, единицы измерения.
- `UNKNOWN_SPECIFICITY_*` — конкретика рядом с «не раскрыто / не зафиксировано», утверждения без источника о пробеле в данных.
- `METHODOLOGY_*` — ошибки методологии (например, цитирование сравнения по разной базе как факта).
- `CITATION_*` — несуществующие/несоответствующие footnotes, поломанные ссылки на source-файлы.

Правила определены в `rule_packs/<stage_id>.yaml`. Каждое правило содержит: `id`, `severity`, `description`, `rationale`, `requires_source_check: bool` (триггерит ли Stage 8c), `forbidden_pattern` или `llm_check_prompt`.

### Severity policy

- **`high`** — артефакт **сохраняется** с заметным warning-banner в начале файла + полный `Sanity-check Report.md`, stage помечается как `completed_with_warnings`. Это default-поведение: для исследовательского пайплайна потерять результат хуже, чем сохранить его с явным предупреждением. Примеры: AUTHORITY-001, NUMERIC sum mismatch без оговорки, ENTITY duplicate id.
- **`medium`** — пишется в `Sanity-check Report.md`, не блокирует, banner не добавляется. Примеры: суффиксы юр. лица не указаны, attribution «по контексту» без явного источника.
- **`low`** — informational, в отчёт. Стилистика, тон, оговорки.

**Режимы выполнения** (CLI-флаги):

- (default) — сохраняет артефакт + report + banner для high; stage status = `completed_with_warnings` если есть high.
- `--strict-consistency` — при наличии high stage помечается `failed`, downstream-стадии не запускаются. Для production-режимов или CI.
- `--accept-high-severity` — high-issues пишутся в report без banner, stage status = `completed`. Для случаев, когда пользователь сознательно принимает остаточный риск.

`--auto-patch` без `--auto-patch-all` патчит только `high` (и независим от трёх режимов выше).

### Test fixtures (regression suite)

Текущие найденные ошибки в Точке фиксируются как regression-тесты в `tests/fixtures/consistency/`:

1. `authority_license_revocation.md` — «акционер отзывает лицензию» (AUTHORITY).
2. `shareholders_sum_over_100.md` — сумма долей >100% без оговорки (NUMERIC).
3. `entity_catalytic_invest_finance.md` — Catalytic People и Invest Finance LLC как одна сущность (ENTITY).
4. `unknown_with_specifics.md` — «состав СД не раскрыт» рядом с «малая численность, нет независимых» (UNKNOWN_SPECIFICITY).
5. `circles_double_count.md` — один круг и в named-leaders, и в unnamed-circles (METHODOLOGY).

Каждая фикстура — короткий markdown с дефектом + ожидаемый список issues. Stage 8a должен на них срабатывать. Запускается в CI отдельным pytest-маркером.

### Cache key для Stage 8

`hash(document_content + rule_pack_yaml + glossary_md + review_prompt_md + mode + severity_policy_version)`.

При изменении rule pack или глоссария кэш инвалидируется автоматически. При перерановке стадии-источника кэш ревью инвалидируется (новый document_content).

### M1: правило `no prose-only facts` (для 3b/5b рендеринга)

После того как 3b/5b отрендерили markdown из валидированного JSON, запускается пост-проверка `validate_render_against_json(markdown, json)`:

1. Из markdown извлекаются все: именованные сущности (по списку `legal_name` + `aliases[]` из JSON), числа/проценты в таблицах, даты, footnote-ссылки.
2. Каждый извлечённый элемент должен иметь соответствие в JSON. Допустимы: переформулировки, синонимы из `aliases[]`, заведомо нейтральные слова (whitelist).
3. Любая сущность/цифра/дата без соответствия — **fail**: рендеринг отклоняется, 3b вызывается повторно с указанием, какие элементы не подкреплены JSON.

Это закрывает дыру: без этой проверки модель может на этапе 3b «дорисовать» процент или ввести новое юр. лицо для красоты прозы, обойдя весь structured pipeline.

### Post-patch re-validation (Stage 8b)

После применения патча обязательная цепочка:

1. `validate_markdown_artifact` (структура).
2. `validate_citation_artifact` (footnotes не сломаны).
3. Для Stage 3/5 — соответствующий M1-валидатор (entity/numeric consistency не нарушена патчем).
4. Если **любая** валидация провалилась — патч откатывается, в `Patch Diff.md` фиксируется «patch rejected by post-validation», issue остаётся в отчёте без исправления.

---

## Рекомендация

**Вариант B**, с уточнённой по фидбеку этапностью.

Обоснование:

1. **Класс ошибок, который мы хотим закрыть, — фактологический и количественный.** Самые болезненные дефекты в исходном артефакте (сумма долей, двоение юр. лиц, double-counting кругов) — это не «модель плохо рассуждает», а «модель не сверяет таблицу с самой собой». Такие вещи надёжно ловятся только структурным валидатором (M1), не LLM-аудитом.

2. **Stage 8 даёт независимый взгляд там, где self-critique в принципе работает плохо.** Кейс с «отзывом лицензии акционером» — пример именно такой: внутри Stage 6 prompt модель уже один раз обосновала этот тезис, и ей дальше надо его атаковать в том же контексте. Cleanroom-ревьюер, не видевший источников и предыдущих рассуждений, делает это естественно.

3. **Аудит-трейл важен для документа, на котором принимаются решения.** Без `Sanity-check Report` и `Patch Diff` пользователь не отличает «модель сама себя поправила хорошо» от «модель сама себя поправила и ослабила ключевой тезис».

4. **Переиспользуемость окупает overhead.** Вариант A заставит копипастить правила между тремя промптами и поддерживать их отдельно. Через 2–3 итерации это станет источником рассинхрона.

### Этапность реализации B (по фидбеку — пересмотрена)

- **Фаза 1 (1.5 дня):** M6 (глоссарий) + shared rule packs (taxonomy + skeleton YAML для Stage 3/5/6) + test fixtures из найденных ошибок Точки. M3 уже частично есть в Stage 6, дописываем для Stage 3/5; M4 добавляем во все три. Фундамент для всего остального.
- **Фаза 2 (1.5 дня):** Stage 8a (review-only) — `review_artifact()` как переиспользуемая функция. Включаем для **Stage 3 и Stage 6** (где основная масса нарушений). Получаем `Sanity-check Report.md` рядом с артефактами + аудит-трейл уже на этом этапе.
- **Фаза 3 (0.5 дня):** M5-light для Stage 6 (authority regex + forbidden patterns). Дешёво, ловит грубые случаи до Stage 8a.
- **Фаза 4 (2 дня):** M1 — **только для Stage 3** для начала. Структурный JSON + валидатор + 3a/3b. После одного-двух реальных прогонов и калибровки — расширяем на Stage 5.
- **Фаза 5 (1 день):** Stage 8b (patch pass) с дефолтом `--review-only` + post-patch re-validation. Включается последним, когда 8a-issues стабильно качественные.
- **Фаза 6 (опционально, 1 день):** Stage 8c (evidence spot-check) для high-severity claims с `requires_source_check`. Делается когда ясно, что 8a даёт ложные срабатывания «по факту правды».

Ценность по фазам:
- После **Фазы 2** — независимое ревью + аудит-трейл для самых проблемных стадий.
- После **Фазы 3** — закрыт класс «акционер отзывает лицензию» в Stage 6 на дешёвом регексе.
- После **Фазы 4** — детерминированно закрыт класс цифровых ошибок и entity-resolution в Stage 3.
- Фаза 5 — про автоматизацию.
- Фаза 6 — про fact-grounding (закрывает разрыв cleanroom-режима 8a).

Эта последовательность отличается от исходной тем, что: (а) M5-light явно сохранён для Stage 6, (б) M1 на Stage 5 отложен до калибровки на Stage 3, (в) Stage 8c вынесен в отдельную опциональную фазу, (г) post-patch re-validation выделен как обязательная часть Фазы 5.

### Условия, при которых стоит выбрать A вместо B

- Если этот пайплайн рассматривается как разовый/прототипный и не будет долгоживущим.
- Если приоритет — закрыть проблему за неделю, а не построить устойчивую защиту.
- Если планируется заменить весь пайплайн на другой подход в обозримом будущем.

В остальных случаях — B.

---

## Refinements after Phase 1+2 implementation (rev. 3, 2026-05-10)

После реализации Phase 1 (commit `3d2e4d6`) и Phase 2 (commit `5db2651`)
проявились детали интеграции, которых не было в исходном плане. Этот блок
не переписывает общий проект, а уточняет последующие фазы. Изначальные
описания фаз выше остаются в силе с поправками ниже.

### Phase 3 — M5-light (regex для Stage 6)

- **Дом кода: `stages_review.py`, не `core_support.py`.** Phase 2 ввёл
  `run_consistency_review()` как переиспользуемую функцию; M5-light живёт
  рядом с ней, чтобы severity policy / banner / report формировались
  централизованно. Новая функция: `lint_artifact_with_patterns(stage_id,
  artifact_text, rule_pack)`.
- **Один объединённый Sanity-check Report**, не отдельный M5-отчёт.
  Issues от regex и LLM мерджатся в один список ДО severity policy.
- **`ConsistencyIssue.source: "regex" | "llm"`** новое поле; в отчёте
  колонка/строка `Source: regex` / `Source: llm`. Cache-key Phase 2 не
  меняется (поле derived from caller, не из cached JSON).
- **Order of operations в `run_consistency_review`:** load rule pack →
  если есть pattern-active правила, прогнать regex → если есть LLM-active
  правила, вызвать `review_artifact()` → merge+dedup → policy/banner/report.
- **Skip-условие расширяется:** Stage 8a + M5-light пропускается ТОЛЬКО
  если нет ни pattern-active, ни LLM-active правил (Phase 2 проверял
  только LLM). Stage 5 (всё пустое) — единственный реальный skip-кейс.
- **Дедуп по `(rule_id, normalized_quote)`:** regex как primary entry
  (точный verbatim quote через `re.search().group(0)`), но если у LLM
  непустой `suggested_fix` — мерджим этот текст в primary. Один issue
  в отчёте, лучший доступный текст совета.
- **Severity canonical from rule pack** (наследуется из Phase 2 fix #1).
  M5-light не присваивает severity; берёт по `rule_id` из rule pack.
- **Заполняемые `forbidden_pattern` в Phase 3:** AUTHORITY_001 +
  METHODOLOGY_001 (тот же или близкий regex — falsifier feasibility
  пересекается с authority). UNKNOWN_SPECIFICITY_001, AUTHORITY_002/003
  — отложены, regex для них либо хрупкий (UNKNOWN), либо лучше во
  второй итерации. NUMERIC_001 — закрывается M1 в Phase 4, regex не
  трогаем.
- **Никаких новых CLI флагов.** `--no-consistency-review` отключает оба
  механизма; `--strict-consistency`, `--accept-high-severity` работают
  одинаково независимо от источника issue.
- **Estimate: 0.5 → 1 день** (интеграция, дедуп, расширение report,
  тесты на dedup и pattern-only короткое замыкание).

### Phase 4 — M1 (структурный JSON для Stage 3)

- **T1. Severity ladder применяется и к M1.** Original spec говорил
  «validator fail → fail stage». Phase 2 ввёл `completed /
  completed_with_warnings / failed` через `--strict-consistency` /
  `--accept-high-severity`. M1-validator failures должны попадать в ту
  же лестницу: например, sum mismatch без оговорки = high severity, но в
  default mode → banner + completed_with_warnings, а не fatal.
- **T2. «No prose-only facts» check живёт ВНУТРИ Stage 3, не в
  `stages_review.py`.** Это retry-логика 3b (если markdown ввёл сущности,
  которых нет в JSON — повторный вызов 3b). Это не review, это generation
  guard. `stages_review` остаётся cleanroom-ревью на финальный markdown.
- **T3. Stage 8a rule pack для stage_3 урезается после Phase 4.**
  NUMERIC_001 (Stage 3) детерминированно закрыт M1 — Stage 8a не должен
  его повторно репортить (шум). Решение: у NUMERIC_001 в `stage_3.yaml`
  очистить `llm_check_prompt` после калибровки M1. Это часть Phase 4
  acceptance.
- **T4. Новый failure mode без артефакта.** Если 3a выдал невалидный
  JSON, валидатор отверг его, и retry не помог — markdown не существует,
  banner вставлять некуда. Это `failed` без artifact-side effects.
  Прописать в Stage 3 контракте.
- **T5. `ConsistencyIssue.source: "regex" | "llm" | "m1_validator"`.**
  M1-validator issues идут в тот же список, что regex/LLM. Severity
  policy / banner / report — единый. M1 issues всегда `source: "m1_validator"`.

### Phase 5 — Stage 8b (auto-patch)

- **Post-patch re-validation chain ОБЯЗАТЕЛЬНО включает Stage 8a
  re-review**, не только citation + markdown + M1. После применения
  патча нужно перепрогнать review: иначе banner может остаться
  неактуальным (high issue устранён, banner всё ещё там), либо
  наоборот патч ввёл новое нарушение, которое banner не отражает.
  Цикл: review → patch → re-review → banner refresh.
- **Patch операционно работает на banner-stripped view** артефакта
  (наследует invariant из Phase 2 fix #2: banner отделён от
  аналитического содержимого). После патча banner вставляется заново
  по результатам re-review.
- **Patch trail: `<Stage> Patch Diff.md`** рядом с артефактом — unified
  diff + список применённых issue (rule_id, severity, source). Если
  post-patch validation отвергла патч — фиксируется «patch rejected
  by post-validation» с причиной.
- **`suggested_fix` поле теперь основной вход патча.** Phase 3
  обеспечивает merge regex/LLM (regex-primary + LLM `suggested_fix`),
  поэтому к Phase 5 у каждого issue будет максимально полезный текст
  правки. Без Phase 3 merge-логики Phase 5 был бы заметно слабее.

### Phase 6 — Stage 8c (evidence spot-check)

- **`requires_source_check` правил vs реально процитированные
  источники — явный gap.** ENTITY_001 в `stage_3.yaml` помечен
  `requires_source_check: true` (планировалась сверка против ЕГРЮЛ),
  но Stage 8c в original плане подаёт ревьюеру snippets ТОЛЬКО из
  цитированных footnotes. ЕГРЮЛ-выписка в footnotes стратегии может
  не быть.
- **Перед Phase 6 нужно решить по каждому `requires_source_check:
  true` правилу:** (а) реально ли verifiable из цитированных
  источников; (б) если нет — снять флаг (правило остаётся cleanroom
  Stage 8a) или (в) добавить mechanism «найти подходящий источник в
  корпусе, даже если не процитирован» (расширение скоупа Phase 6).
- **Текущий список `requires_source_check: true`** (по rule packs Phase
  1+2): ENTITY_001 (stage_3), CITATION_001 (stage_3), METHODOLOGY_001
  (stage_5), CITATION_002 (stage_5/6), NUMERIC_002 (stage_6). По
  каждому пройтись на старте Phase 6.
- **Phase 6 остаётся опциональной.** Решение запускать — после
  Phase 3+4 на основе data из реальных прогонов: если Stage 8a даёт
  много false positives «по факту правды», Phase 6 нужен; если low —
  можно отложить или отменить.

---

## Refinements after Phase 3 implementation (rev. 4, 2026-05-10)

После реализации Phase 3 (M5-light regex linter + интеграция с Phase 2
LLM-actor через `run_consistency_review`, см. ветку с коммитом, который
пользователь принимает после ревью) часть мест в плане Phase 4 / 5 / 6
получила конкретные опоры в коде, которых не было на момент rev. 3.
Этот блок не отменяет уточнения rev. 3; он надстраивается над ними.

Секция включает доработки по фидбеку второго ревьюера от 2026-05-10
(центральная поправка — gating role M1, см. ниже).

Ключевые опоры в коде, появившиеся к концу Phase 3:

- `stages_review.ConsistencyIssue` — frozen dataclass с полем
  `source: "regex" | "llm"` (default `"llm"` для обратной совместимости с
  Phase 2 cached payloads). Поле — единое расширение для всех актуаторов.
- `stages_review.lint_artifact_with_patterns(stage_id, artifact_text,
  rule_pack, *, logger=None) -> list[ConsistencyIssue]` — самостоятельный
  актуатор без Claude-вызовов. Выбрасывает `ValueError` при
  невалидной regex; вызывающая сторона трактует это как setup failure
  (аналогично malformed YAML в Phase 2).
- `stages_review.dedup_issues(list[ConsistencyIssue]) ->
  list[ConsistencyIssue]` — детерминированный merge по ключу
  `(rule_id, normalized_quote)`. Order of precedence в Phase 3: regex
  primary, LLM secondary; LLM `suggested_fix` мерджится в primary, если
  у primary он пуст.
- `run_consistency_review` теперь работает по сценарию `load pack →
  regex pass → LLM pass (если есть llm_check_prompt) → merge+dedup →
  severity policy → banner + Sanity-check Report`. Pattern-only стадия
  поддержана: при отсутствии `llm_check_prompt` строится synthetic
  `ReviewResult`, Claude не вызывается.
- В Sanity-check Report у каждого issue есть строка `**Source:** \`regex|llm\``
  (локализовано как `Источник:` в ru). Format закреплён в
  `docs/STAGE_CONTRACTS.md` § Stage 8a.

### Phase 4 — M1 (структурный JSON для Stage 3) — обновлённый план

Уточнения rev. 3 (T1–T5) остаются в силе. Дополнения:

> **Архитектурное правило (центральное для Phase 4).** M1 — это в первую
> очередь **gating validator** в structured pipeline `3a → validator →
> 3b`: невалидный 3a JSON НЕ ПОПАДАЕТ на этап 3b markdown rendering,
> retry-логика 3a/3b или (после исчерпания попыток) failure без
> артефакта. Это блокирующий шаг, а не post-hoc reviewer.
>
> Reporting integration (T8) — это ВТОРИЧНАЯ роль M1: те validation
> findings, которые валидатор может выразить как issue (sum mismatch с
> explicit oговоркой, частично разрешимые duplicates), surface-ятся
> через `precomputed_issues` в Sanity-check Report. Без блокирующей
> валидации M1 теряет ключевую ценность Phase 4 — «не допустить
> плохой markdown», а не «повесить banner после факта».
>
> Эти две роли НЕ взаимозаменяемы. Phase 4 должна реализовать обе:
> (а) primary — gating валидатор внутри Stage 3, (б) secondary —
> precomputed_issues bridge в `run_consistency_review` для unified
> отчётности.

- **T6. M1 validator как третий актуатор `ConsistencyIssue.source`.**
  Расширить enum в `stages_review.py`: добавить
  `ISSUE_SOURCE_M1_VALIDATOR = "m1_validator"` и добавить значение в
  `ALLOWED_ISSUE_SOURCES`. Default остаётся `"llm"` — никакие Phase 2
  cached payload-ы не ломаются. Phase 4 НЕ должен бампить severity
  policy version (issue-level metadata, не политика).

- **T7. M1 validator — отдельная функция с типизированным outcome,
  отделённым от reporting issues.** Reporting (`ConsistencyIssue`) и
  gating (block 3b / retry 3a / fail stage) — РАЗНЫЕ концепции, не
  смешивать в один list. Validator возвращает структурированный
  outcome; orchestrator отдельно использует его для control flow и
  отдельно — для reporting bridge (T8).

  Сигнатура (предлагаемая):

  ```python
  # stages.py или новый stages_m1.py

  @dataclass(frozen=True)
  class M1ValidationFinding:
      """Single finding from a deterministic M1 validation check."""
      rule_id: str            # AUTHORITY_001 / ENTITY_001 / NUMERIC_001 / ...
      severity: str           # canonical from rule pack
      quote: str              # verbatim substring of the rendered markdown
                              # (or "" for findings that only exist in JSON-space)
      issue: str              # human-readable narrative
      suggested_fix: str      # may be empty
      blocking: bool          # True → block 3b until 3a is retried or stage fails

  @dataclass
  class M1ValidationOutcome:
      """Result of running the M1 validator on a 3a JSON payload."""
      findings: list[M1ValidationFinding]

      @property
      def blocking_findings(self) -> list[M1ValidationFinding]:
          return [f for f in self.findings if f.blocking]

      @property
      def reportable_findings(self) -> list[M1ValidationFinding]:
          # Both blocking and non-blocking findings flow into the Sanity-check
          # Report on the runs where 3b actually rendered an artifact — i.e.
          # when blocking_findings was empty (or became empty after retry).
          # On retry-exhaust runs there is no markdown to attach a report to;
          # see T8/T12 for that failure path.
          return list(self.findings)

  def validate_stage_3_entities(
      json_path: Path | dict,
      *,
      logger: logging.Logger | None = None,
  ) -> M1ValidationOutcome:
      """Run deterministic checks on the validated 3a JSON.
      Severity is canonical from rule_packs/stage_3.yaml (Phase 2 fix #1
      invariant). Caller is responsible for converting findings into
      ConsistencyIssue when passing them to run_consistency_review()."""
  ```

  Findings конвертируются в `ConsistencyIssue` отдельной helper-функцией
  (например, `m1_findings_to_issues(outcome) -> list[ConsistencyIssue]`),
  которая просто проставляет `source="m1_validator"`. Это держит
  reporting type изолированным от validator-specific полей вроде
  `blocking`.

  Четыре уровня ошибок, которые НЕ надо смешивать:

  1. **Setup / config failure** (validator-схема не загружается,
     malformed `rule_packs/stage_3.yaml`, JSON-схема файла валидатора
     не парсится, отсутствует обязательный config) → `raise ValueError`
     → orchestrator трактует как setup error → `ReviewOutcome(status=
     "failed", report_path=None)`. Тот же путь, что у malformed YAML в
     Phase 2 и у broken regex в Phase 3. Это ошибка КОДА/КОНФИГА, не
     данных.
  2. **LLM-output schema failure** (3a сгенерировал JSON, который не
     удовлетворяет declared schema — отсутствует required field,
     неправильный тип, нарушены обязательные инварианты вроде
     `entity_id` уникальности) → НЕ `raise`. Это **recoverable
     generation failure**: orchestrator перепрогоняет 3a с указанием,
     какие поля не сошлись (стандартный retry-loop). На исчерпании
     попыток — `failed` без артефакта (T4/T12 из rev. 3). M1
     возвращает специальную форму outcome для этого кейса (например,
     `M1ValidationOutcome.schema_violation: SchemaViolation | None`),
     либо отдельная функция `parse_and_validate_schema()` поднимает
     `SchemaViolationError`, который orchestrator ловит и
     интерпретирует как retry signal. НЕ путать с #1: 3a выдал плохой
     JSON — это поведение модели, не баг в коде валидатора.
  3. **Validation finding** (sum >100% без оговорки, duplicate
     `entity_id` через alias-set match, double-counting круга) → JSON
     валиден структурно, но нарушает domain rule. Возвращается как
     `M1ValidationFinding` с `blocking` ИЛИ `non-blocking`, в
     зависимости от severity и природы ошибки (например, sum mismatch
     с явным [INFERRED]-тегом — non-blocking medium; без оговорки —
     blocking high). Конвертируется в `ConsistencyIssue` для
     reporting; gating-флаг решает, блокировать ли 3b.
  4. **Parser uncertainty** (нестандартный формат поля, поле
     частично парсится, есть сомнения) → НЕ `raise`, НЕ blocking.
     Возвращается как non-blocking medium `M1ValidationFinding` с
     явной формулировкой неуверенности, ИЛИ warning-лог + продолжить
     best-effort. Если артефакт можно сохранить — сохранить с issue,
     не падать. При сомнениях между #3 и #4 склоняться к #4 (issue,
     не blocking).

- **T8. Reporting integration M1 issues — через `precomputed_issues`
  параметр `run_consistency_review`.** Это ТОЛЬКО bridge для unified
  отчётности; основная блокирующая роль M1 живёт внутри Stage 3
  (см. архитектурное правило выше). Phase 4 расширяет сигнатуру:

  ```python
  def run_consistency_review(
      *,
      stage_id: str,
      artifact_path: Path,
      args: Namespace,
      logger: logging.Logger,
      prompts_dir: Path,
      rule_packs_dir: Path,
      glossary_path: Path,
      precomputed_issues: Iterable[ConsistencyIssue] = (),  # NEW
  ) -> ReviewOutcome:
  ```

  Имя параметра `precomputed_issues` (а не общее `extra_issues`)
  выбрано осознанно: контракт — это issues, которые уже произведены
  ДРУГИМ детерминированным актуатором (M1 validator) ДО вызова
  Stage 8a. Это не generic dump для произвольных issue из любого
  места кода — иначе функция со временем превратится в свалку. Если
  в Phase 5+ появятся новые источники (например, citation validator),
  они должны идти по тому же контракту: «детерминированный pre-stage
  actuator, выход уже типизирован как `ConsistencyIssue`».

  Stage 3 orchestrator:

  ```python
  # ── Primary M1 role: gating between 3a JSON and 3b markdown. ──────
  m1_outcome: M1ValidationOutcome = validate_stage_3_entities(
      stage_3_json_path, logger=logger
  )
  if m1_outcome.blocking_findings:
      # 3a output is unsafe to render. Per T4/T12: retry 3a with
      # explicit feedback about which findings blocked, up to N
      # attempts. On exhaust, return failed without artifact (Stage 8a
      # is not invoked in this branch — there is no markdown to review).
      ...
  stage_3_md_path = render_3b(stage_3_json_path, ...)

  # ── Secondary M1 role: surface validation findings in report. ─────
  m1_issues: list[ConsistencyIssue] = m1_findings_to_issues(m1_outcome)
  outcome = run_consistency_review(
      stage_id="stage_3",
      artifact_path=stage_3_md_path,
      ...,
      precomputed_issues=m1_issues,
  )
  ```

  Внутри `run_consistency_review`: `merged = dedup_issues(
  list(precomputed_issues) + regex_issues + llm_issues)`. M1 — первый
  в списке, поэтому primary в дедупе. Precedence: m1_validator >
  regex > llm. M1 выводы детерминированы и структурны — при коллизии
  с LLM на той же цитате M1 narrative/severity побеждают.

  Важно: `m1_findings_to_issues` НЕ фильтрует blocking-findings —
  они тоже идут в отчёт (см. `reportable_findings` свойство в T7).
  Если blocking-finding устранён ретраем 3a — он не попадёт в
  `m1_outcome` следующего прогона; если retry исчерпан и stage
  failed без артефакта — `run_consistency_review` не вызывается, и
  findings уже отражены в логах ретраев + в Stage 3 failure-протоколе.

- **T9. Skip-условие в `run_consistency_review` после T3.** Phase 4
  очищает `llm_check_prompt` у `NUMERIC_001` в `stage_3.yaml` (T3 из
  rev. 3). Если параллельно `forbidden_pattern` остаётся пустым (а он
  останется — для NUMERIC мы НЕ заполняем regex), то NUMERIC_001
  перестаёт быть active actuator-ом в `_pattern_active_rules` /
  `_llm_active_rules`. Это OK: M1 issues для NUMERIC всё равно
  попадают через `precomputed_issues`, минуя active-actuator filter.
  Но существующий pre-flight `if not pattern_rules and not llm_rules:
  return skipped` нужно ОСТАВИТЬ С ОГОВОРКОЙ: skip только когда И
  `precomputed_issues` пуст. Иначе M1-only стадия (где все
  llm_check_prompt опустошены) даст skipped status, и M1 issues
  потеряются. Конкретно:

  ```python
  precomputed_list = list(precomputed_issues)
  if not pattern_rules and not llm_rules and not precomputed_list:
      return ReviewOutcome(status="completed", skipped=True, ...)
  ```

  Тест — обязательная часть Phase 4 acceptance.

- **T10. Sanity-check Report и Source-метка для M1.** Уже работает
  «бесплатно» в рендере — `**Source:** \`{issue.source}\`` подставит
  `m1_validator`. Никаких изменений в `render_sanity_report` не
  требуется. Локализация label-ов остаётся прежней.

- **T11. Cache-key Stage 8a не меняется.** M1 живёт ВНЕ
  `compute_review_cache_key` — это input от orchestrator, не часть
  cleanroom review. Cached LLM response остаётся валидным даже если
  M1 выдал новые issues. Это by design: LLM ревью кэшируется отдельно
  от M1 validator, который сам быстрый и детерминированный.

- **T12. Failure mode без артефакта (T4 из rev. 3) — уточнённый
  возврат.** Если 3a выдал невалидный JSON и retry не помог, Stage 3
  возвращает orchestrator-у sentinel «no artifact, no review». В этом
  случае `run_consistency_review` НЕ должен вызываться вообще —
  artifact-сайд эффекты (banner, report) некому применять. Прописать
  в Stage 3 контракте: «при отсутствии markdown артефакта Stage 8a
  пропускается, stage status = failed».

### Phase 5 — Stage 8b (auto-patch) — обновлённый план

Уточнения rev. 3 остаются в силе. Дополнения, мотивированные Phase 3:

- **T13. Auto-patch и regex-only issues.** Phase 3 issues с
  `source="regex"` имеют ПУСТОЙ `suggested_fix` по построению (regex
  не синтезирует текст правки). Phase 3 дедуп мерджит LLM
  `suggested_fix` в regex-primary; для случаев, когда LLM актуатор
  отсутствует (pattern-only стадия или LLM не нашёл этот же quote),
  `suggested_fix` остаётся пустым.

  Решение для Phase 5:

  - **Вариант A (рекомендован):** auto-patch ПРОПУСКАЕТ regex-only
    issues без `suggested_fix`. Они остаются в Sanity-check Report,
    но не патчатся. В `Patch Diff.md` появляется строка `skipped:
    rule_id (regex-only, no suggested_fix)`. Пользователь видит, что
    issue не закрыт.
  - **Вариант B:** добавить опциональное поле `suggested_fix_template`
    в rule pack (на rule, не на issue). M5-light подставляет шаблон в
    `suggested_fix` при создании issue. Требует обновления
    `forbidden_pattern`-rule schema и YAML-валидации.

  Вариант A проще и не требует расширения rule pack schema; принять
  его как default Phase 5. Вариант B — если на реальных прогонах
  обнаружится, что AUTHORITY/METHODOLOGY regex-only часто не имеют
  LLM-парного issue и пользователю реально нужны патчи.

- **T14. M1-issue auto-patch — отдельный кейс, ПО УЗКОЙ ВЫБОРКЕ
  правок.** Соблазн «детерминированно поправить таблицу долей»
  опасен: если 3a JSON содержит неверные доли, валидатор знает только
  что сумма не сходится, но НЕ знает, какая строка ошибочна. Авто-
  пересчёт ownership structure без источника → patcher изобретает
  факты, потом banner снят и пользователь думает, что проблема
  закрыта. Это хуже, чем оставить issue в отчёте.

  Поэтому Phase 5 deterministic patcher для M1-issues применяется
  **только в очень узких случаях**, где правка не требует знания
  внешних фактов:

  - удалить или закомментировать строку `Итого: NN%` (когда сумма
    очевидно неверна и итог сам по себе — производное от строк выше);
  - добавить inline-note рядом с расходящейся таблицей:
    «⚠️ сумма долей = {actual}%, требует ручной проверки»;
  - drop явно дублирующейся строки entity (когда M1 уже подтвердил
    дубликат через alias-set match и обе строки имеют идентичные
    долю/роль).

  НЕ применяется: пересчёт долей, переназначение entity_id, замена
  имён, добавление «недостающего» entity. Эти случаи остаются issue
  в Sanity-check Report без авто-правки; пользователь правит вручную.

  Это значит, у Phase 5 patcher-а минимум три ветки: LLM
  `suggested_fix`-based (для llm/regex с merged fix), regex-only skip
  (T13), M1 deterministic patch ПО ALLOWLIST правок (узкая выборка
  выше; всё, что не в allowlist, не патчится).

- **T15. Post-patch re-review (rev. 3) уже учитывает обе ветки.**
  Re-run `run_consistency_review` после патча прогоняет regex + LLM
  + (после T8) M1 — если патч ввёл новое нарушение в любом из трёх
  актуаторов, оно появится в обновлённом отчёте, banner будет
  пересоздан.

### Phase 6 — Stage 8c (evidence spot-check) — обновлённый план

Уточнения rev. 3 остаются в силе. Точечные дополнения:

- **T16. Phase 3 не повлияла на список `requires_source_check: true`.**
  AUTHORITY_001 и METHODOLOGY_001, для которых Phase 3 заполнил
  `forbidden_pattern`, оба имеют `requires_source_check: false` — они
  про внутреннюю логику и feasibility, не про факт-чек по источнику.
  Текущий gap-анализ rev. 3 остаётся валиден без правок.

- **T17. M5-light regex-issues могут стать кандидатами Phase 6, если
  в будущем флаг `requires_source_check: true` появится у
  pattern-active правила.** Phase 6 должен фильтровать кандидатов
  по `(severity == "high") AND requires_source_check`, не по
  `source`. То есть и LLM, и regex, и M1 issues с этим флагом —
  кандидаты. Phase 6 имплементация: при сборке `evidence_candidates`
  не делать `if issue.source == "llm"` — оно невалидно после Phase 3.

### Phase 6+ — операционные доработки (опционально)

Не блокирующее, но стоит зафиксировать как backlog:

- **Overlap-based dedup.** Phase 3 дедуп использует exact
  `normalized_quote`. Реальные пары regex/LLM issues часто имеют
  разной длины quote («Т-Технологии отзовут банковскую лицензию» от
  regex vs «Если Т-Технологии отзовут банковскую лицензию у Точки»
  от LLM). Они НЕ схлопываются текущим дедупом — в отчёте появляется
  два issue на rule с разными substring-quote. Если шум станет
  заметным после нескольких реальных прогонов Stage 6, добавить
  substring-overlap дедуп: если normalized quote одного является
  подстрокой другого, merge с приоритетом более узкого (regex по
  построению) как primary. Реализация — расширение `dedup_issues()`,
  не отдельной функцией.

- **Hardcoded entity tokens в regex whitelist — оставить как есть до
  устойчивого dynamic alias extraction.** AUTHORITY_001 /
  METHODOLOGY_001 содержат `т[\-‑\s]?технологи\w*` как fixture-specific
  precision boost. Соблазн «после Phase 4 заменить на alias-list из
  M1 JSON» преждевременен: до тех пор, пока dynamic alias extraction
  не доказано устойчиво работает на разнообразных prod-прогонах,
  удалять hardcoded token нет смысла — он повышает recall на
  известном дефекте и почти не создаёт FP (`т[\-‑\s]?технологи` —
  специфическая морфема, шансов случайного матча мало).

  Стратегия: hardcoded и dynamic whitelist СОСУЩЕСТВУЮТ. Phase 4 (если
  доберёмся до alias-list extraction) генерирует regex-расширения из
  M1 JSON, ДОПОЛНЯЯ статический whitelist, а не заменяя его. Удаление
  hardcoded — только после нескольких prod-прогонов с компаниями,
  где dynamic alias extraction отработал корректно.

  Расширение whitelist на другие материнские холдинги (Сбер, ВТБ,
  Газпромбанк) — точечно и по факту, при первой реальной встрече
  такого кейса в Stage 6 артефакте.

---

## Refinements after Phase 4 implementation (rev. 5, 2026-05-10)

После реализации Phase 4 (M1 валидатор для Stage 3 + 3a/3b split +
`precomputed_issues` bridge) и двух раундов peer-AI ревью часть
конкретики Phase 4.5 / 5 / 6 стала точечно опираться на код, а не на
планы. Этот блок не отменяет rev. 3/4 уточнения; он надстраивается над
ними. Ниже — только то, что меняет план следующих фаз.

**Central invariants for Phase 5 (post peer-AI review of rev. 5):**

1. **Markdown auto-patch НЕ закрывает M1-проблему**, если исходная
   structured JSON inconsistency осталась. Patcher должен явно
   различать **JSON-level patch** (меняет 3a payload → rerun M1 →
   rerender 3b) и **markdown-only patch** (только текст артефакта
   → rerun Stage 8a, M1 не пересчитывается).
2. **`m1_json_patch` — транзакция all-or-nothing.** Snapshot
   `(artifact, payload, report, banner)` перед patch → выполнить
   цепочку schema/M1/rerender/citation/markdown/Stage-8a → откат
   к snapshot на любом fail. Не оставляем артефакты в полу-патченном
   состоянии.
3. **Issue post-patch status — явное поле** в Sanity-check Report
   (T25). Каждый finding после Stage 8b имеет один из:
   `resolved | markdown_annotated | patch_rejected | skipped | None`.
   Без этого `markdown_annotated` finding неотличим от не-патченного.

T20-T25 ниже формализуют эти три инварианта.

Ключевые опоры в коде, появившиеся к концу Phase 4:

- **`stages_m1.py`** — модуль с `SchemaValidationResult`,
  `M1ValidationFinding`, `M1ValidationOutcome`, `parse_and_validate_schema`,
  `validate_stage_3_entities`, `m1_findings_to_issues`,
  `render_blocking_feedback`. Все три M1 проверки (ENTITY_001 alias-set,
  NUMERIC_001 sum ±0.5pp + disclaimer logic, METHODOLOGY_001
  unit_name+entity double-count) реализованы и покрыты тестами.
- **Schema 3a JSON** — `entities[]` как canonical registry (globally
  unique `entity_id`), таблицы (shareholders/executives/circles/
  appointments/external_speakers) ссылаются через `entity_id_ref`.
  Обязательные поля: row-level `is_partial: bool` в shareholders[],
  `unit_name: str` в circles[] (semantic id оргединицы),
  `evidence_quote ≥ 10 chars`, `source_file`. Metadata:
  `as_of_date | null`, `data_completeness: full|partial|sparse`,
  `notes: str` (содержательность валидируется — `-`/`n/a`/`—`/`...`
  и т.п. не считаются disclaimer).
- **`run_consistency_review(precomputed_issues=...)`** —
  типизированный канал для детерминированных pre-stage актуаторов.
  Skip-условие учитывает непустой `precomputed_issues` (T9).
- **Dedup precedence** — `_SOURCE_PRECEDENCE = {m1_validator: 0,
  regex: 1, llm: 2}`. Primary entry на коллизии — наиболее
  достоверный источник; `suggested_fix` от secondary мерджится,
  если primary пустой.
- **MAX_STAGE_3A_RETRIES = 2** в `stages.py`. Schema failure и
  blocking M1 finding одинаково триггерят retry-loop. Cached
  extracts (`_processing/_extracts_extract/`) переживают retry.
- **Stage 3 контракт** — теперь возвращает `(Path,
  M1ValidationOutcome) | None`. Orchestrator backward-совместим с
  legacy Path-return (test mocks).

### Phase 4.1.5 — 3a payload persistence (next concrete change after Phase 4)

- **T24. Persist 3a JSON payload — это первое маленькое изменение
  после Phase 4, до Phase 5.** В rev. 5 я ставил это как «Phase 5
  prep»; peer review (двух раундов) справедливо указал, что это
  observability для Phase 4, а не подготовка к patcher-у. Сделать
  как ближайший минорный фикс — даст материал для калибровки M1
  до auto-patch.

  Phase 4.1.5 = один-два дня работы, скоуп ограничен persistence +
  тестами. Не блокирует Phase 4.5 / 4.6 / 5.

  Состав:
  - `_processing/stage_3_payload.json` — последний schema-valid
    payload (тот, по которому рендерилось 3b). Перезаписывается на
    каждом успешном Stage 3. Гарантия: содержимое этого файла
    соответствует артефакту `Org Structure (Hypothesis) {company}.md`.
  - `_processing/stage_3_failed_attempts/{n}.json` или `{n}.txt` —
    payloads ВСЕХ промежуточных retry-попыток, если loop исчерпался
    без артефакта (T4/T12). Schema-violating ответы записываются как
    `.txt` (raw text от модели), schema-valid но domain-rule-failing
    payloads — как `.json` с приложенным sidecar
    `{n}.findings.json` (snapshot M1 findings). Без этого отладка
    retry-exhaustion невозможна.
  - `_processing/stage_3_failed_attempts/` чистится в начале нового
    успешного Stage 3 run (чтобы failed attempts из прошлой попытки
    не путали оператора, разбирающего текущий fail).
  - Все записи — внутренний кэш, не артефакт. `--clean` стирает их
    вместе с `_processing/`.

  Это **снимает T32**: T32 (recovery cache) поглощается T24 —
  один lifecycle вопрос, не два.

### Phase 4 prod calibration findings (rev. 5.3, 2026-05-10)

После реализации Phase 4 + 4.1.5 проведены три prod-прогона Stage 3
с `--from-stage 3 --skip-research --skip-search` на копиях `Runs/`:
**OZON** (21 файл), **МТС Банк** (28 файлов), **Точка Банк**
(22 файла). Phase 4.1.5 persistence работала корректно: `stage_3_payload.json`
писался на каждом успехе, `stage_3_failed_attempts/` ни разу не понадобился
(retry-exhaust не случался). Калибровка дала четыре design decisions,
которые здесь и фиксируются.

**T33. M1 retry behaviour на prod-данных** (closed):
- 2/3 runs: 1 attempt, immediate success.
- 1/3 runs (Точка Банк): attempt 1 schema fail → retry → attempt 2 success.
  Cached pass-1 chunks → дешёвый retry.
- 0/3 runs: retry-exhausted (failed_attempts/ не создан).
- M1 0 blocking findings на всех 3 runs.
- **Вывод:** retry-loop работает как safety net для редких schema
  fails. MAX_STAGE_3A_RETRIES = 2 калибровка (Phase 4) подтверждена.
  Tolerance ±0.5pp NUMERIC_001 на этих данных не активировалась — пока
  не пересматриваем.

**T34. M1 exact-only — сознательное design choice, не TODO** (closed):
- METHODOLOGY_001 на МТС Банк / Точка Банк сработал в Stage 8a
  (LLM cleanroom), но НЕ в M1: один и тот же оргблок попал в
  `category="named_leader"` и `category="unnamed_leader"`, но с
  **семантически близкими, но не идентичными** `unit_name` ("Департамент
  банковской стратегии" vs "Департамент стратегии банковского бизнеса";
  "Head of Machine Learning" vs "ML / Data Science").
- Решение: **M1 остаётся exact-match**. Fuzzy match (Levenshtein /
  token-set ratio) в hard gate даёт неправильный tradeoff — false
  positive блокирует генерацию 3b и стоит дороже false negative.
  Семантический overlap — задача Stage 8a (LLM-уровень) и/или
  Phase 5 patcher с annotation.
- Не вносить fuzzy normalize в `_normalize_unit_name` в `stages_m1.py`.
  Текущая нормализация (whitespace + case) — единственно правильная
  для deterministic M1.

**T35. Phase 4.5 — defer + scope reformulation** (open, paused):
- Текущая формулировка Phase 4.5 (deterministic prose check для
  entities/numbers/footnotes против JSON) **не закрывает доминирующий
  fail mode** на этих 3 runs.
- Доминирующий класс — `UNKNOWN_SPECIFICITY_001` (2/3 runs):
  внутри prose сосуществуют утверждение "состав СД полностью
  непубличен" и конкретные числа "9 членов, 5 независимых" /
  "0 независимых". Это **prose-contradiction**, а не fabricated
  footnote и не prose-only entity.
- "Fabricated footnote" контракт (правило 2 в 3b промпте) на этих
  данных удерживается — drift не замечен.
- Решение: Phase 4.5 **остаётся открытой**, но с переоформленным
  scope. Если делать — то как отдельный «prose contradiction
  detector» («claim X не раскрыто» рядом с «X = N»), а не как
  лёгкий хвост Phase 4. Это уже большая фаза с собственным design
  pass. До тех пор — закрывается Stage 8a.

**T36. Phase 4.6 — paused/deferred per T48** (superseded by Robust
completion mode):
- Прогоны Phase 4.1.5 останавливались до Stage 5 (`Ctrl+C` после
  Stage 8a review). До 2026-05-11 calibration данных по Stage 5 не
  было.
- **2026-05-11 (single session):** калибровочная пробежка
  на N=1 (Точка Банк, исторический prod артефакт) + partial N=2 (МТС
  Банк, Stage 5 запущен в этой сессии — finished с citation locator
  failure но контент 68KB пригоден). OZON попытки degenerated (LLM
  заходил в edit-existing режим из-за уже лежавшего `Analytics/Facts
  and Figures.md` от Phase 4 calib), 3-я попытка остановлена
  пользователем — OZON не в калибровочной выборке. Side-finding
  (footnote numbering gap, Точка Банк) закрыт через T47.
- **Findings:** Точка Банк → 1 METHODOLOGY candidate (3,004 vs 8,53
  млрд ₽ МСФО 2023, подтверждён пользователем). МТС Банк → 1 NUMERIC
  unit-mix candidate (footnote `[^53]` "112 435 млрд" vs body "112,4
  млрд"). **Разные классы**, recurring pattern across artifacts **не
  выявлен**. См. подсекцию «Phase 4.6 calibration status (2026-05-11,
  N=1 + partial N=2)» ниже для полных таблиц.
- **Acceptance bar — обновлён под T48.** Историческое условие
  «+2 prod Stage 5 runs (OZON, МТС Банк) → N=3 → ≥2/3 same T41 class»
  заменено на T48 4 критерия: recurring (≥2 prod runs, same class) +
  deterministic + low FP + blocks user trust. На текущей выборке
  условие «recurring same class» не выполнено. Phase 4.6 paused — не
  запускать без stronger evidence (см. T48).

**T37. Phase 5 — annotation/markdown-note-first** (open, recommended next):
- На 3 runs Stage 8a выдал findings, которые **в основном patch'аются
  как markdown-note**, не как JSON-level patch:
  - METHODOLOGY_001 (semantic duplicate) → markdown_note ("⚠️ Этот
    оргблок упомянут в обеих категориях — verify"); JSON patch не
    делать (M1 exact-only это и не ловит).
  - UNKNOWN_SPECIFICITY_001 → markdown_note (split prose в "не
    раскрыто" + "[INFERRED]: N — требует верификации").
  - ENTITY_001 (OZON, "Ozon Fintech / Ozon Bank" в одной ячейке) —
    markdown_note ("⚠️ Возможно слияние двух юрлиц"); JSON patch
    нельзя (M1 не видел этот случай — JSON корректен).
- Это согласуется с rev. 5.2 T20: «JSON-level patch разрешён ТОЛЬКО
  когда duplicate entity полностью unreferenced…» — на prod-данных
  такой safe-case не встречался ни разу. **Default route — markdown_note**,
  JSON patch остаётся редким исключением.
- Phase 5 надо проектировать **report/annotation-first**, не
  «fix everything». T22 transactional `m1_json_patch` остаётся в
  плане как rare path.

**Из этого следует для приоритизации (superseded by T48, 2026-05-11):**
- Phase 5 PR-1 (annotation auto-patch) — **done** (commits `ef0d29e` +
  T44 fix `300abe2` + T47 microfix `5075c04`).
- Phase 5 PR-2 (`m1_json_patch`) — **deferred per T48** до первого
  observed T20-safe case в prod; на 3 Phase 4 calib runs + Phase 4.6
  partial этот случай не встречался.
- Phase 4.5 — отложить, при возврате — переоформить scope под prose
  contradiction.
- Phase 4.6 — **paused/deferred per T48** (см. Robust completion mode).
- M1 не расширять fuzzy-логикой.
- **Next priority — end-to-end pipeline completion** на чистой компании
  с текущими guards, не expansion of deterministic validator surface.
  См. T48 acceptance.

### Phase 4.5 — deterministic "no prose-only facts" check

> **Status (rev. 5.3): superseded by T35.** Этот scope (deterministic
> markdown↔JSON check для entities/numbers/footnotes) на 3 prod-прогонах
> Phase 4.1.5 не покрыл доминирующий fail mode (`UNKNOWN_SPECIFICITY_001`
> prose-contradictions). Phase 4.5 deferred; при возврате — переоформить
> scope как «prose contradiction detector». См. T35 в секции «Phase 4
> prod calibration findings (rev. 5.3)». T18/T19 ниже сохранены как
> исходный план для сравнения.

T2 из rev. 3 был частично закрыт промптом 3b (правило "footnote each
factual row from a row's `source_file`" + "never invent footnotes for
rows that do not exist in the JSON"). Phase 4 ограничился промпт-уровнем;
deterministic постпроверка отложена.

- **T18. Решение Phase 4.5 — после первых 2-3 prod-прогонов.** Если
  3b модель устойчиво держит контракт (no prose-only entities, no
  fabricated footnotes), Phase 4.5 отменяется. Если drift замечен —
  реализация:
  - парсер markdown извлекает: именованные сущности (по
    `entities[].legal_name` + `aliases[]`), все `\d+%` числа в
    таблицах, footnote-имена файлов;
  - каждый элемент сверяется со списками из 3a JSON;
  - mismatch — retry 3b с указанием, какие элементы не подкреплены
    JSON (один retry, не два — 3a уже прошёл валидацию, дешевле
    починить 3b чем повторно гонять 3a).
- **T19. Phase 4.5 живёт в `stages.py` рядом с stage_3_org_structure,
  не в `stages_review.py`.** Это generation guard (по rev. 3 T2), не
  cleanroom review. `validate_render_against_json(markdown, json)`
  возвращает `ValidationResult` (аналог `SchemaValidationResult`);
  caller интерпретирует как retry signal.

### Phase 5 — Stage 8b (auto-patch) — переработанный план

Уточнения rev. 3/4 (T13-T15) остаются в силе. После peer review T20-T23
переписаны: routing table вместо «четырёх веток», разделение
JSON-level / markdown-only patches, более консервативная M1 политика.

**Default route per T37 — `markdown_note`; `m1_json_patch` остаётся
rare path.** На 3 prod-прогонах Phase 4.1.5 (OZON / МТС Банк / Точка Банк)
ни одного T20-safe кейса для JSON-level патча не встретилось: M1 дал
0 blocking findings во всех run-ах, а Stage 8a findings (METHODOLOGY
semantic, UNKNOWN_SPECIFICITY, ENTITY slash-merged) по своей природе
не патчатся через 3a JSON. Phase 5 проектируется как
annotation/report-first; routing table в T21 отражает это порядком
ветвей (markdown-routes сверху, `m1_json_patch` — последним). Готовые
шаблоны для трёх калибровочных кейсов — в T38.

- **T20. M1-issue patch policy — резко ограничен.** Исходный rev. 5
  T20 предлагал «drop duplicate ENTITY row» автоматически — peer
  review справедливо отверг это: удаление row из `entities[]`
  registry требует переназначения ВСЕХ `entity_id_ref` в shareholders/
  executives/circles/appointments/external_speakers. Без provenance
  tracking это уже не «safe patch». Текущая политика Phase 5:

  - **ENTITY_001 (M1):**
    - JSON-level patch разрешён ТОЛЬКО когда duplicate entity
      полностью **unreferenced** в payload (ни одной строки в
      других массивах с `entity_id_ref == <duplicate_id>`). В этом
      редком случае — удалить unreferenced row, rerun M1 на
      patched payload, rerender 3b.
    - Все остальные случаи — **report-only**. Issue остаётся в
      Sanity-check Report, banner присутствует, ручная правка
      пользователя.
  - **NUMERIC_001 (M1):**
    - Markdown-only patch: добавить inline note рядом с shareholder
      таблицей «⚠️ сумма долей = {actual}%, требует ручной проверки»;
      и/или удалить вводящую в заблуждение строку `**Итого: NN%**`.
      **НЕ** менять `share_pct` (patcher не знает, какая строка
      ошибочна).
    - Этот patch НЕ устраняет M1 finding (JSON остался прежним).
      Finding ОСТАЁТСЯ в обновлённом Sanity-check Report с явным
      статусом `markdown_annotated` (см. T25). Banner показывается до
      тех пор, пока пользователь не починит JSON и не перепрогонит
      Stage 3.
  - **METHODOLOGY_001 unit_name branch (M1):**
    - JSON-level patch разрешён ТОЛЬКО когда дубликат unit row с
      `category="unnamed_leader"` полностью пуст (`named_leaders ==
      []` AND `unnamed_members == []`) — это явный «забытый
      дубликат». Удалить эту row, rerun M1 на patched payload,
      rerender 3b.
    - Иначе — report-only.
  - **METHODOLOGY_001 entity branch (M1):**
    - НЕ патчить (rev. 5 T20 уже так). Дубликат entity между
      named_leaders / unnamed_members — реальный конфликт
      источников, patcher не должен выбирать арбитра.

- **T21. Source-routing table для Phase 5 patcher.** Формализуем
  четыре route, каждый имеет explicit входы / allowed rules /
  verification / skip conditions:

  Порядок ветвей в таблице — порядок default-приоритета (per T37):
  markdown-routes сверху как доминирующий путь, `m1_json_patch` —
  последним, как rare path для T20-safe случаев.

  | Route | Trigger | Modifies | Allowed rules | Verification | Skip if |
  |---|---|---|---|---|---|
  | `m1_markdown_note` | `source="m1_validator"` + NUMERIC_001 | markdown artifact only | NUMERIC_001 | rerun `lint_artifact_with_patterns` + Stage 8a re-review | finding not NUMERIC_001 |
  | `regex_markdown_patch` | `source="regex"` + non-empty `suggested_fix` (merged from LLM) | markdown artifact only | any LLM-active rule with regex preflight | rerun regex + Stage 8a re-review | `suggested_fix` пустой (T13: regex-only skip) |
  | `llm_suggested_patch` | `source="llm"` + non-empty `suggested_fix` (включая Stage 8a findings METHODOLOGY semantic / UNKNOWN_SPECIFICITY / ENTITY slash-merged — см. T38) | markdown artifact only | any LLM-active rule | rerun Stage 8a re-review | `suggested_fix` пустой |
  | `m1_json_patch` | `source="m1_validator"` + finding eligible per T20 JSON policy (rare; на 3 prod-прогонах не встречалось) | 3a JSON payload + rerender 3b | ENTITY_001 (unref only), METHODOLOGY_001 (empty dup only) | rerun `validate_stage_3_entities`, rerun citation/markdown validation on rendered 3b | finding not eligible, OR `--review-only` |

  Routing table — это первичный контракт Phase 5, не свалка веток.
  Любой новый rule_id Phase 5+ должен явно попасть ровно в один
  route или быть `report-only`.

- **T22. Post-patch re-validation — разделено по типу патча; m1_json_patch
  транзакционен (all-or-nothing).** Из peer review (двух раундов):
  markdown patch не закрывает M1-проблему, если JSON inconsistency
  осталась; m1_json_patch должен быть строго atomic.

  - **`m1_json_patch` — транзакция all-or-nothing (invoked rarely:
    T20-safe cases only).** Перед началом —
    snapshot `(artifact_md, payload_json, sanity_report_md,
    banner_state)` в `_processing/stage_8b_snapshots/{patch_id}/`.
    Цепочка:
    1. apply patch к 3a JSON payload (in-memory copy);
    2. rerun `parse_and_validate_schema` на patched payload — должен
       пройти (если patcher сломал schema — это bug в patch
       allowlist, не recoverable);
    3. rerun `validate_stage_3_entities` на patched payload —
       targeted finding должен исчезнуть, новые blocking findings
       НЕ должны появиться;
    4. rerender 3b → markdown — должен вернуть непустой результат;
    5. citation validation + markdown validation на новом markdown;
    6. Stage 8a re-review с `precomputed_issues = new M1 outcome`.

    Если **любой** шаг 2-6 fails → откат: восстановить snapshot
    целиком (artifact + sanity report + banner). В `Patch Diff.md`
    фиксируется `patch rejected: <step> failed (<reason>)`,
    исходный issue остаётся в отчёте без правки.

    Snapshots чистятся через сутки или при `--clean`; всегда
    держится последние 5 на стадию для post-mortem.

  - **После `m1_markdown_note`:** JSON не менялся → M1 НЕ
    пересчитывается; исходный finding ОСТАЁТСЯ в отчёте со
    статусом `markdown_annotated` (см. T25). Citation + markdown
    validation на patched markdown → Stage 8a re-review с тем же
    `precomputed_issues`. Откат тоже сделать транзакционным
    (snapshot + restore on validation fail), но цепочка короче.

  - **После `regex_markdown_patch` / `llm_suggested_patch`:**
    JSON не менялся, M1 не пересчитывается (если он есть для
    стадии). Стандартная Phase 2 post-patch цепочка: citation +
    markdown validation + Stage 8a re-review. Транзакционность
    та же (snapshot + restore on validation fail).

  Banner отражает текущее состояние Sanity-check Report. Если в
  отчёте остался M1 finding (например, NUMERIC_001 после
  markdown-only annotate), banner показывается, status =
  `completed_with_warnings`. Это by design: пользователь должен
  знать, что JSON-уровень не починен.

- **T23. Удалить из rev. 5.** «Четыре ветки patcher» заменены
  routing table в T21. Branch-определение через source + rule_id,
  а не через ad-hoc condition tree.

- **T25. Issue post-patch status — явное поле в отчёте.** Sanity-check
  Report должен явно показывать, что произошло с finding после
  Stage 8b. Новое поле `ConsistencyIssue.post_patch_status` (default
  `None` для read-only прогонов):

  | Status | Когда устанавливается | Render в отчёте |
  |---|---|---|
  | `None` (default) | Stage 8b не запускался ИЛИ issue не было покрыто patch policy | стандартный H3 issue блок |
  | `resolved` | `m1_json_patch` успешно применён + finding исчез на re-run | H3 issue блок с пометкой `**Status:** ✅ resolved (Stage 8b)`; перенесено в секцию `## Resolved by patch` в конце отчёта |
  | `markdown_annotated` | `m1_markdown_note` применён; JSON не менялся | H3 issue блок с пометкой `**Status:** ⚠️ markdown_annotated — JSON-level issue persists; manual fix required`; остаётся в основной секции `## Issues` |
  | `patch_rejected` | Любой route попытался patch, но post-validation отвергла | H3 issue блок с пометкой `**Status:** ❌ patch_rejected (<reason>)`; остаётся в `## Issues` |
  | `skipped` | Issue eligible per route, но `--review-only` режим | пометка `**Status:** ⏸ patch available but skipped (--review-only)` |

  Это закрывает «не выглядеть как нерешённая ошибка без контекста» —
  оператор сразу видит, в каком состоянии findings после Stage 8b.
  Без этого markdown_annotated finding неотличим от не-патченного, и
  пользователь не понимает, что JSON остался плохим.

  Реализация: добавить optional поле в `ConsistencyIssue` (default
  `None`, source/cache совместимость не ломается); расширить
  `render_sanity_report` строкой `**Status:**` под `**Source:**`,
  только если статус не `None`. Status НЕ участвует в severity policy
  или banner — banner определяется наличием high-severity findings,
  как раньше. SEVERITY_POLICY_VERSION НЕ бампим.

  **Backward compatibility (acceptance Phase 5):**
  - `ConsistencyIssue.post_patch_status` — `Optional[str] = None`,
    как `source` в Phase 3. Старые cached payloads
    (`_processing/stage_8a_cache/*.json` от Phase 2-4) без этого
    поля грузятся без миграции.
  - Тест: `render_sanity_report` корректно строит отчёт для issue
    с `post_patch_status=None` (рендерится без `**Status:**` строки).
  - Тест: cache hit с Phase 2-4 payload не падает при coerce в
    `ConsistencyIssue` (поле просто отсутствует в JSON).

- **T38. Calibration-derived case templates для Phase 5 patcher.** Три
  шаблона ниже выведены из 3 prod-прогонов Phase 4.1.5 (см. T33-T37 и
  Phase 4 calibration findings). Они конкретизируют, как именно patcher
  должен оформлять `markdown_note` для доминирующих Stage 8a-классов
  на момент калибровки. Каждый шаблон закреплён за route из T21; все
  три идут через `llm_suggested_patch` (source = Stage 8a LLM), не
  через `m1_json_patch`.

  - **METHODOLOGY_001 — semantic duplicate (МТС Банк / Точка Банк).**
    Один и тот же оргблок попал и в `named_leader`, и в
    `unnamed_leader` с близкими, но НЕ идентичными `unit_name`
    (например, "Департамент банковской стратегии" vs "Департамент
    стратегии банковского бизнеса"). M1 это не ловит by design (T34,
    exact-only).
    - Route: `llm_suggested_patch`.
    - Markdown patch: добавить inline warning рядом с дублирующейся
      строкой: `> ⚠️ Этот оргблок упомянут в обеих категориях
      (named_leader / unnamed_leader) под близкими названиями —
      verify источник и при необходимости объедините вручную.`
    - JSON НЕ трогать: finding из Stage 8a, не из M1; M1 payload
      корректен по своим инвариантам.

  - **UNKNOWN_SPECIFICITY_001 — prose-contradiction (МТС Банк /
    Точка Банк).** В одном prose-блоке сосуществуют утверждение
    «состав СД полностью непубличен» и конкретные числа («9 членов,
    5 независимых» / «0 независимых»). Доминирующий fail mode на
    калибровке (2/3 runs).
    - Route: `llm_suggested_patch`.
    - Markdown patch: разделить prose на две части —
      (1) «состав СД не раскрыт публично» оставить как утверждение
      о публичности; (2) конкретные числа вынести в отдельный
      sentence/bullet с маркером `[INFERRED]: N — требует
      верификации (источник косвенный, см. footnote …)`.
    - JSON НЕ трогать: prose уровень рендеринга 3b, в JSON-payload
      эти числа могут законно присутствовать как sourced/partial/gap
      context (через row-level evidence + `metadata.notes`); расширения
      schema под `is_inferred` для Stage 3 нет.

  - **ENTITY_001 — slash-merged row label (OZON case).** В таблице
    рендеринга 3b встречается row, в котором два юрлица слиты в одну
    ячейку (например, "Ozon Fintech / Ozon Bank"). M1 этот случай не
    видел (в JSON entities[] записи раздельные); проблема возникает
    на этапе рендеринга 3b.
    - Route: `llm_suggested_patch`.
    - Markdown patch: добавить inline warning под таблицей: `> ⚠️
      Возможно слияние двух юрлиц в одной строке — рекомендуется
      разбить на отдельные rows (Ozon Fintech и Ozon Bank).`;
      опционально — если patcher уверен в split — предложить две
      раздельные rows как diff (но не применять автоматически без
      manual review).
    - JSON НЕ трогать: источник проблемы в рендеринге 3b, не в 3a
      payload.

  Шаблоны — стартовая база; новые калибровочные кейсы (Stage 5
  prod-прогоны, Phase 4.6) добавляются как T38.x по тому же формату
  (Route / Markdown patch / Что НЕ трогать).

- **T43. Phase 5 PR-1 known limitation — `m1_markdown_note` anchor —
  «первый Итого/Total в артефакте».** В PR-1 anchor для NUMERIC_001
  поиск идёт по первому совпадению regex'а `\b(итого|total)\b` в
  markdown-артефакте. Это покрывает Stage 3 happy-path (один
  shareholder table → один Итого), но если Stage 3b или (позже)
  Stage 5b начнут рендерить несколько total-строк ДО shareholder
  table'а (например, executive compensation totals, performance
  totals), annotation ляжет не туда.

  Mitigation на момент калибровки:
  - **Detect:** в Phase 5 calibration runs смотреть на Patch Diff —
    если `m1_markdown_note` ложится на нерелевантную row, фиксировать
    как T43.x case.
  - **Fix path:** добавить контекст-aware anchor — искать первый
    Итого ПОСЛЕ shareholder-table header (`| Акционер | Доля |` или
    аналог), либо нести anchor-метаданные из 3b как hidden HTML
    comment (`<!-- m1-numeric-anchor -->`).
  - **Severity:** non-blocking для PR-1, но stage-gate перед PR-2 /
    Phase 5 calibration на 3+ prod-прогонах.

  Reason: PR-1 — annotation-first; ложный anchor не разрушает данные,
  но снижает signal-to-noise в Sanity Report. Калибровка должна это
  поймать раньше, чем оператор перестанет читать Patch Diff.

- **T44. Operational invariant — Stage 8b validators сравнивают
  pre-vs-post regression sets, НЕ абсолютное наличие проблем.** Поймано
  на первом OZON apply прогоне Phase 5 PR-1 (commit `300abe2`):
  `_post_patch_verify` валидировал patched markdown через
  `validate_citation_artifact(...)` с критерием «нет issues», но Stage 3
  прод-артефакты регулярно содержат loose footnote metadata (missing
  filename / page locator) — pre-existing data-quality, не вина patcher'а.
  Абсолютный критерий приводил к 100% rollback rate на проде.

  **Правило (применимо ко ВСЕМ будущим Stage 8b validators, включая
  PR-2 JSON-level):**
  - Validator вычисляет `pre_set` (на original artifact/payload) и
    `post_set` (на patched).
  - Rollback триггерится ТОЛЬКО при непустом `post_set - pre_set` —
    т.е. patcher ВВЁЛ новую проблему.
  - Pre-existing issues, унаследованные от upstream stage'ов, — НЕ
    зона ответственности Stage 8b; они адресуются на уровне Stage 3/5/6.

  **Аналогия с уже существующей high-severity проверкой:** rollback
  при `new_total_high > original_high_count`, не при `total_high > 0`.
  Тот же паттерн — Stage 8b отвечает за «не сделать хуже», а не за
  «починить всё, что нашёл».

  **Реализация в PR-1:** citation pre/post через `set(post_issues) -
  set(pre_issues)`. Для PR-2 (`m1_json_patch` + payload mutation) тот
  же контракт: `validate_stage_3_entities` на оригинальном payload →
  baseline; на patched payload → comparison; rollback только при
  НОВЫХ findings.

  **Тесты:** `tests/test_consistency_fixtures.py` секция «Phase 5 / T44»
  фиксирует контракт двумя кейсами: (a) pre-existing citation issues
  НЕ блокируют apply; (b) patcher-introduced `[^99]` orphan ref всё
  ещё триггерит rollback.

### Phase 4.6 — M1 для Stage 5 (НЕ блокирует Phase 5)

> **Status (rev. 5.5, T48): paused/deferred.** Per Robust completion
> mode roadmap reset (см. секцию T48), Phase 4.6 не запускается без
> stronger evidence: ≥2 prod runs surfacing one and the same
> deterministic-checkable T41 class with recurring pattern. N=1 (Точка
> Банк) + partial N=2 (МТС Банк) дали ОДНУ candidate каждый — РАЗНОГО
> класса (METHODOLOGY vs NUMERIC unit-mix); это не основа для retry-loop
> архитектуры. T39-T42 architectural plan ниже остаётся как historical
> record. Domain inconsistencies для Stage 5 — surfaced через Stage 8a
> report + Stage 8b annotation, не через новый M1 retry-loop. Hard
> gate на Stage 5 — только broken citation format (уже работает) и
> `--strict-consistency`.

> **Numbering note (rev. 5.3):** исходно этот блок имел теги T25-T28
> (rev. 5), что коллидировало с Phase 5 / T25 `post_patch_status`
> (rev. 5.2). В rev. 5.3 теги перенумерованы → **T39-T42** (Phase 5 /
> T25 — канонический). Старая нумерация T25-T28 НЕ используется ни в
> одном внешнем артефакте кроме исторических commit messages
> (`6012624` Phase 4 implementation), на которые ссылок из живого
> кода/тестов нет.

Peer review: Phase 4.6 — это отдельная архитектурная работа уровня
Phase 4, а не «хвостик» Phase 5. Stage 8b/Phase 5 НЕ должен ждать
M1 для Stage 5 — Phase 5 работает на тех findings, которые есть
(regex + LLM на Stage 6, regex + LLM + M1 на Stage 3, только LLM
выключен на Stage 5 в baseline). Phase 4.6 и Phase 5 могут идти
параллельно или в любом порядке после Phase 4.

В rev. 3 расширение M1 на Stage 5 значилось как «после калибровки
Phase 4». После реализации Phase 4 паттерн стабилизировался; что
переносится в Stage 5:

- **T39. Архитектурный паттерн остаётся:** `5a (LLM → JSON) →
  parse_and_validate_schema → validate_stage_5_facts → retry × N →
  5b (LLM → markdown)`. MAX_STAGE_5A_RETRIES = 2 по аналогии.
  Stage 5 возвращает `(Path, M1ValidationOutcome)` — orchestrator
  передаёт `precomputed_issues` в Stage 8a unchanged.
- **T40. Stage 5 schema отличается** — фокус на `facts[]`/`figures[]`,
  не на `entities[]`. Но invariants переносятся:
  - globally-unique IDs (`fact_id`, `figure_id`);
  - `evidence_quote ≥ 10 chars` + `source_file` per row;
  - `data_completeness` + `notes` на metadata уровне;
  - row-level `is_inferred: bool` (аналог `is_partial`) для меток
    [INFERRED]/косвенных выводов.
- **T41. Domain checks для Stage 5** — другие, чем для Stage 3:
  - NUMERIC: единицы измерения консистентны (млрд руб / млн руб
    не смешаны в одной таблице);
  - METHODOLOGY: разные базы сравнения (по чистой прибыли vs по
    выручке) явно маркированы;
  - CITATION: footnote-target существует в materials (детерминированно
    через `validate_citation_artifact` — уже есть в коде).
- **T42. Решение запускать Phase 4.6 — после 2-3 prod-прогонов
  Phase 4.** Если M1 на Stage 3 даёт мало false-positive и
  retry-loop сходится за ≤ 2 попытки, Phase 4.6 запускается. Если
  калибровка показывает проблемы (например, ENTITY_001 retry часто
  исчерпывается из-за упорства модели в alias-overlap) — сначала
  чинить Phase 4, потом расширять.

#### Phase 4.6 calibration status (2026-05-11, N=1 + partial N=2)

Калибровка Phase 4.6 разбилась на два этапа в одной сессии 2026-05-11:

**N=1 — Точка Банк (полноценный prod артефакт, исторически имевшийся).**
`Runs/Точка Банк/_processing/stage_5_facts_initial_draft.md`, 23.5KB.
Остальные 4 копии в `Runs/Точка Банк_phase4_calib`, `_phase5_calib`,
`_phase5_stage6`, `_phase5_stage6_apply` — md5-идентичны исходному.
Тип артефакта: чистая таблица фактов и цифр.

**Partial N=2 — МТС Банк (Stage 5 attempt в этой же сессии).**
`Runs/МТС Банк_phase4_calib/_processing/stage_5_facts_repaired_draft.md`,
68KB. Stage 5 запущен через `orchestrator.py "МТС Банк" --from-stage 5
--workdir "..." --skip-research --timeout 2400` и завершился со статусом
"Stage 5 failed" из-за **11 footnotes без page/slide/line locator** —
контрактное нарушение цитатного формата, но _content-wise_ артефакт
полный (95 footnotes, таблицы, секции по Play-to-Win). Repaired draft
сохранён для diagnostics и пригоден для калибровки T41. Initial draft
(452 bytes) — degenerate LLM output ("ожидаю разрешения на запись");
repair pass дал реальный контент. Это **partial** калибровка: контент
есть, citation contract нарушен — для T41 (не CITATION) это не помеха.

**OZON — НЕ часть калибровочной выборки.** Три попытки orchestrator
Stage 5 для OZON в этой сессии: (1) timeout 1200s на финальном compile;
(2) compile прошёл за 2400s, но LLM degenerated (Pre-flight self-audit
без контента — попадание в conversational-agent режим из-за
существующего `Analytics/Facts and Figures.md` от Phase 4 calib в той
же папке); (3) после rename existing файла → `.bak` запуск был
остановлен пользователем. Корневая причина degenerate output — это
**infrastructure finding** (LLM compile reads existing Analytics file
and edits instead of regenerating), не Phase 4.6 calibration data.

**Notable side-finding (orchestrator/Stage 5, not M1 territory):** жанр
Stage 5 output **различается между компаниями**. Точка Банк → таблица
фактов (Facts & Figures); МТС Банк → полный Playing-to-Win документ с
секциями Winning Aspiration / Where to Play / How to Win / Capabilities
/ Management / Risks. Likely причина — наличие `Strategy (Hypothesis)
МТС Банк.md` в Materials/, которое LLM подхватил как template. Это
отдельный issue для Stage 5 contract definition, не Phase 4.6.

##### Distribution нарушений по T41 классам — Точка Банк (N=1)

| Класс | Found | Notes |
|---|---|---|
| NUMERIC unit-mix (млрд vs млн в одной таблице) | 0 | везде млрд ₽ |
| METHODOLOGY (разные базы без маркировки) | 1 candidate | "Чистая прибыль МСФО 2023 = 3,004 млрд ₽" в таблице vs "8,53 млрд ₽ за 2023" в bullet той же секции под заголовком "АО «Точка», МСФО". Detectable только при structured JSON; подтверждено пользователем как реальный баг |
| CITATION (broken target) | 10 | уже покрыто Stage 8b `validate_citation_artifact` |
| Period mismatch без маркера | 0 | все периоды явно подписаны |
| Currency mismatch | 0 | везде ₽ |
| Inferred без маркера | 0 | где приближение — везде "~" или "оценочная" |
| Footnote numbering gap (bonus) | 1 | `[^12]` пропущен между `[^11]` и `[^13]` — закрыто T47 |

##### Distribution нарушений по T41 классам — МТС Банк (partial N=2)

| Класс | Found | Notes |
|---|---|---|
| NUMERIC unit-mix (млрд vs млн в одной таблице) | 1 candidate | footnote `[^53]` body говорит "капитал **112 435 млрд** руб. (+47%)", основной текст артефакта — "Капитал МСФО — **112,4 млрд** руб." Likely unit/scale typo; exact source unit needs manual verification. Detectable regex'ом sanity-check на absurd magnitudes (значение в «млрд» > 1000) |
| METHODOLOGY (разные базы без маркировки) | 0 | все ROE/NIM/CIR/ЧП с явными периодами; квартальные vs годовые явно подписаны |
| CITATION (broken target) | 11 (page locator) | footnotes `[^38]`, `[^55]`, `[^57]`, `[^62]`, `[^63]`, `[^65]`, `[^81]`, `[^91]`, `[^93]`, `[^96]` без page/slide/line; `[^96]` placeholder. Уже покрыто Stage 8b |
| Period mismatch без маркера | 0 | все периоды явно подписаны |
| Currency mismatch | 0 | везде ₽; USD упомянут только в макроконтексте |
| Inferred без маркера | 0 | дисклеймер на старте + явные маркировки "не верифицирован" / "оценка" |
| Footnote numbering gap | 0 (visual scan) | в Sources секции `[^1]..[^96]` без видимых gaps; точный regex-чек не запускался |

##### Cross-stage T41 summary

| Company | T41 class found | Class repeat with other artifact? |
|---|---|---|
| Точка Банк (N=1) | METHODOLOGY (3,004 vs 8,53 млрд ₽ МСФО 2023) | no |
| МТС Банк (partial N=2) | NUMERIC unit-mix (112 435 vs 112,4 в footnote ^53) | no |

**Каждый артефакт = один candidate, но РАЗНОГО класса.** Это первичный
сигнал, что доминирующих recurring T41 классов на данной выборке нет.

**Go/no-go status (T48-aligned):** на калибровочной выборке не выявлено
ни одного T41 класса с **recurring pattern across artifacts** —
условие, необходимое для добавления нового deterministic guard под T48
принципами (recurring + deterministic + low FP + blocks trust).
Историческое условие T42 «≥2-3 нарушения одного типа на артефакт» тоже
не выполнено — каждый артефакт дал один candidate, не два-три. **Phase
4.6 переведена в paused/deferred** (см. T48 секцию «Robust completion
mode»). Заметка: если в будущем планируется ещё одна prod-калибровка
Stage 5, требуется отдельный fix для OZON-style degenerate output
(rename/clear existing `Analytics/Facts and Figures.md` до запуска);
без этого новые runs могут не дать данных.

- **T47. Footnote numbering gap detection (deterministic).** Найдено в
  N=1 артефакте как side-finding. Реализовано как **opt-in** параметр
  `check_sequential_numbering: bool = False` в `validate_citation_artifact`
  (`core_support.py`), включён только в Stage 8b pre/post regression
  flow (`stages_patch.py`, T44-совместимо: gap в `pre` cancels gap в
  `post`, не блокирует apply-mode на pre-existing gaps). НЕ включён в
  Stage 5 finishing block: на N=1 + partial N=2 нет калибровки на
  false-positive rate (gap может быть legit если промежуточный footnote
  удалён при редактировании). 4 unit-теста в `test_coverage_expansion.py`:
  opt-in default off, gap detect, contiguous no-gap, multi-gap, single-ref.

### Phase 6 — Stage 8c — без изменений после Phase 4

- **T29. Phase 4 не повлияла на список `requires_source_check: true`.**
  NUMERIC_001 (stage_3) не был в списке; ENTITY_001 (stage_3) и
  CITATION_001 (stage_3) остаются в списке без изменений. Phase 6
  T17 (filter by `(severity, requires_source_check)`, не по `source`)
  остаётся валидным — m1_validator findings с `requires_source_check`
  тоже кандидаты Phase 6.
- **T30. ENTITY_001 в Phase 6 — двухслойная проверка.** M1
  детерминированно ловит alias-set / legal_name дубликаты внутри
  3a JSON. Phase 6 evidence spot-check — для случаев, когда 3a
  «честно» решил, что два юрлица разные, но ЕГРЮЛ/SEC выписка
  показывает обратное (т.е. М1 false negative из-за неполного alias
  списка). Это complementary, не дублирующий слой; в Phase 6 input
  снэппеты строятся из `evidence_quote` + `source_file` shareholder
  rows.

### Operational notes

- **T31. Удаление legacy `prompts/stage_3_org_structure.md`** —
  cleanup после 1-2 успешных prod-прогонов Phase 4. Rollback path
  обеспечен git history (commit Phase 4 содержит файл целиком),
  отдельная документация старого промпта не нужна. До удаления —
  добавить в начало файла комментарий `<!-- DEPRECATED in Phase 4 —
  see stage_3a_org_structure_json.md and stage_3b_org_structure_render.md
  --> ` чтобы случайный читатель не считал его актуальным контрактом.
- **T32. Удалён — поглощён T24** (см. выше). 3a payload persistence
  и debug cache — единый lifecycle вопрос, не два независимых пункта.
