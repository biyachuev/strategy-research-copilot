# Pipeline Outputs — Operator Reference

> Что считается финальным результатом, что — review-aid, что — диагностика,
> а что — non-canonical мусор, который можно игнорировать.

Этот документ — operator-facing контракт по артефактам. Он отражает текущий
**robust-completion mode** (T48): pipeline должен дойти до final
Playing-to-Win артефакта; guards surface проблемы, но **не блокируют**
завершение, кроме явных hard gates.

---

## Output contract

### Canonical final outputs

Только эти файлы считаются финальным результатом pipeline для оператора:

| Файл | Что это |
|---|---|
| `Strategy (Hypothesis) {company}.md` | **Финальный Play-to-Win стратегический документ.** Единственный canonical strategy artifact. Содержит disclaimer-banner в шапке. |
| `Analytics/Strategy Confidence {company}.md` | Evidence-based confidence scoring report (Stage 7). |
| `Analytics/Strategy Confidence {company}.json` | Confidence scoring data в машинном виде. |

> ⚠️ Файл `Strategy {company}.md` **без** «(Hypothesis)» prefix —
> **non-canonical** (см. ниже). Любой такой файл в workdir — legacy/manual
> artifact, **не** результат pipeline.

### Stage-specific canonical intermediates

Не «финальный результат», но persistent operator-readable выходы конкретных стадий:

| Файл | Стадия | Что это |
|---|---|---|
| `Org Structure (Hypothesis) {company}.md` | Stage 3 | Гипотеза по organizational structure. Disclaimer-banner в шапке. |
| `Analytics/Facts and Figures.md` | Stage 5 | Структурированные facts & figures с цитатами. |
| `sources.json` | Stage 2 / R0-R4 | URL → file manifest с tier'ами и метаданными. |

### Review / guard outputs

Производятся Stage 8a (consistency review) и Stage 8b (patch routing).
**Review-aid only by default** — не блокируют pipeline, не правят canonical артефакты.

| Файл | Что это | Когда генерится |
|---|---|---|
| `{artifact-stem} Sanity-check Report.md` | Список найденных нестыковок с severity (high/medium/low), источником (`m1_validator`/`llm`/`regex`), цитатой и suggested fix. | После каждой стадии, к которой подключён Stage 8a (по умолчанию: Stage 3, Stage 6). |
| `{artifact-stem} Patch Diff.md` | Diff-формат предложенных правок, **review-only по умолчанию**. Применяется только при `--apply-patches`. | Каждый раз когда Sanity Report содержит routable findings. |

Stem совпадает с canonical артефактом, например:
- `Strategy (Hypothesis) X5 Group Sanity-check Report.md`
- `Org Structure (Hypothesis) X5 Group Patch Diff.md`

### Intermediate / diagnostic outputs (`_processing/`)

Всё, что внутри `_processing/`, — **диагностика и resume-state**. Оператор
обычно не читает напрямую, но может полезно при debug:

| Файл/паттерн | Что это |
|---|---|
| `_processing/processing.log` | Полный structured log запуска. |
| `_processing/run_args.json` | Зафиксированные CLI args для воспроизводимости. |
| `_processing/run_manifest.json` | Что и когда было выполнено (per-stage manifest). |
| `_processing/completed_stages.json` | Resume state (`--from-stage` использует). |
| `_processing/stage_1_queries.json` | Сгенерированные search queries. |
| `_processing/stage_2_search_results.json` | Сырые результаты Stage 2 web search. |
| `_processing/stage_2_raw/` | Сырые скачанные web pages (если есть). |
| `_processing/stage_3_payload.json` | Schema-valid Stage 3 структурный payload (input для M1 validator). |
| `_processing/stage_3_failed_attempts/*` | Все retry попытки Stage 3 generation, если были schema fails. |
| `_processing/stage_5_facts_initial_draft.md` | Сохранённый failed draft Stage 5 для диагностики (citation-repair retry). |
| `_processing/stage_5_facts_repaired_draft.md` | Repaired draft после retry (если был). |
| `_processing/stage_6_strategy_initial_draft.md` | Аналогично для Stage 6. |
| `_processing/stage_8a_cache/` | Кеш cleanroom review (по cache key) для дешёвой повторной валидации. |
| `_processing/_extracts_extract*`, `_splits/` | Промежуточные chunked extracts из Pass 1 для Stage 5/6. |

### Source / input materials (не pipeline outputs)

Эти директории — **вход**, а не выход pipeline:

| Путь | Что это |
|---|---|
| `Materials/IR Research/{company}/{pdf,md}/` | IR-материалы скачанные R0-R4 substage или вручную положенные оператором. |
| `Materials/Articles/` | Web articles, скачанные Stage 2 (формат `T{tier}_{domain}_{title}.md`). |

### Non-canonical / suspicious

| Паттерн | Что делать |
|---|---|
| `Strategy {company}.md` (**без** «(Hypothesis)» prefix) в workdir root | **Non-canonical.** Pipeline в robust-completion mode такой файл **не создаёт**. Если он есть — это (a) legacy artifact с прошлых версий, (b) user-curated copy, (c) manual rename. Pipeline его игнорирует, но не удаляет автоматически. Оператор сам решает — оставлять, переименовать или удалить. |
| Любой `*.md` в workdir root, не входящий в canonical / intermediate / review списки выше | Аналогично — non-canonical. Pipeline'у не принадлежит. |

---

## Robust-completion workflow (operator)

Default production-like run после T48:

1. **Запустить pipeline нормально:**
   ```bash
   python3 orchestrator.py "{Company}" --context "..." --language ru \
       --search-engine ddg --max-articles 20 --timeout 2400
   ```
2. **Не включать `--strict-consistency` по умолчанию** — оно превратит
   medium findings в pipeline failures и сорвёт robust completion.
3. **Не включать `--apply-patches` по умолчанию** — оно автоматически
   применит предложенные guard'ом правки к canonical артефактам.
   Использовать только когда явно тестируется patch behavior на конкретном корпусе.
4. **Прочитать финальный `Strategy (Hypothesis) {company}.md`** — это
   основной operator deliverable.
5. **Прочитать `* Sanity-check Report.md` и `* Patch Diff.md`** как
   review-aid: что guard'ы обнаружили, какие правки рекомендуют.
6. **Medium findings трактовать как analyst review items**, не как
   pipeline failures. High findings — индикатор реальной проблемы, требует
   внимания.

### Когда использовать non-default флаги

| Флаг | Когда |
|---|---|
| `--strict-consistency` | CI / audit runs, где high-severity findings должны блокировать merge / publish. **Не** на каждодневных аналитических прогонах. |
| `--apply-patches` | Только на calibration / experimental прогонах **копии** корпуса, пока patch behavior не доверяешь для данной компании. По умолчанию (review-only) patcher эмиттит Patch Diff, но не трогает canonical артефакты. |
| `--accept-high-severity` | Continue past high-severity findings even в strict mode. Use sparingly. |
| `--review-stage-5` | Включает Stage 8a для Stage 5 (Facts and Figures). По умолчанию выключен — Stage 5 rule-pack пока pattern-only / empty в proposal terms. |

### `--from-stage` и `--skip-research`

Для повторных прогонов на уже скачанной research-базе:

```bash
python3 orchestrator.py "{Company}" --from-stage 3 --skip-research \
    --context "..." --timeout 2400
```

- `--skip-research` — пропускает R0-R4 IR-research substage (тяжёлый);
  Materials/ переиспользуется из прошлого прогона.
- `--skip-search` — пропускает только Stage 2 web search; R0-R4 ещё бежит.

> Default-on для calibration re-runs: `--skip-research`. См.
> [.ai-sessions memory entry](../.ai-sessions.md) feedback_skip_search_default.

---

## Artifact hygiene rules

Сформулировано **descriptively**, без code-enforcement (пока):

1. **Pipeline-owned canonical outputs имеют предсказуемые имена** —
   все они в таблицах выше с явным template'ом
   (`Strategy (Hypothesis) {company}.md`, `* Sanity-check Report.md`, etc.).
2. **Diagnostic outputs живут в `_processing/`** — никакой Stage кода не
   должен писать диагностические артефакты в workdir root.
3. **Source / input materials живут в `Materials/`** — pipeline их не
   изменяет (только читает); R0-R4 пишет туда новые файлы.
4. **Если в workdir root появляется .md файл, не входящий в canonical /
   intermediate / review списки** — он **non-canonical unless explicitly
   promoted by user**. Pipeline такой файл не создаёт и не использует.

Возможные будущие enforcement-механизмы (НЕ реализованы; F2 backlog):

- Warning при наличии non-canonical `Strategy {company}.md` (без «(Hypothesis)»).
- Cleanup-command (`orchestrator.py --cleanup-non-canonical`).
- Auto-move strayed diagnostics из root в `_processing/`.
- Output-manifest JSON со списком canonical outputs текущего прогона.

Текущий статус — **docs-only contract**, без runtime enforcement.
