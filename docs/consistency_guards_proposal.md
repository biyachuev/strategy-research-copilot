# Consistency Guards — Proposal & Requirements

**Дата:** 2026-05-10 (rev. 3 — добавлены уточнения после реализации Phase 1+2; см. секцию «Refinements» в конце документа)
**Контекст:** анализ артефакта `Runs/Точка Банк/Org Structure (Hypothesis) Точка Банк.md` выявил 8 классов внутренних нестыковок (двоение юр. лиц, сумма долей >100%, double-counting кругов, приписывание акционеру полномочий регулятора и пр.). Cессия Codex параллельно обнаружила тот же класс ошибки в Stage 6 (falsifier про отзыв лицензии «Т-Технологиями»). Текущий пайплайн содержит preflight self-check внутри `prompts/stage_6_strategy_generation.md` (это не отдельный LLM-критик, а silent-аудит внутри того же generation call — фактически реализация M3 в одной стадии), но ни структурного промежуточного представления, ни независимого ревью нет.

Этот документ фиксирует два самосогласованных варианта реализации защитных мер и рекомендацию.

---

## Общий каталог мер

Меры пронумерованы как в обсуждении (M1–M7 — для inline-стадий, Stage 8 — отдельная).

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

**Архитектурное замечание.** Stage 8 реализуется не как «одна стадия в конце пайплайна», а как переиспользуемая функция `review_artifact(stage_id, path, rule_pack, mode)`, вызываемая из orchestrator после нужных стадий (3, 5, 6 — в выбранной комбинации). Кэш-ключ: `hash(document + rule_pack_version + glossary_version + review_prompt_version + mode)`. Это позволяет переиспользовать ревью при идентичных входах и не ломать нумерацию основных стадий.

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
