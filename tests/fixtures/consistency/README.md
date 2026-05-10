# Consistency regression fixtures

Каждая фикстура — короткий markdown-фрагмент с одним известным дефектом
из ревью артефакта Точки + ожидаемый список issues, которые должны
поднять Stage 8a (Phase 2) или M5-light (Phase 3) на этом фрагменте.

Структура:

- `<case>.md` — фрагмент артефакта (Stage 3 / 5 / 6) с дефектом.
- `<case>.expected.json` — ожидаемые issues. Поля:
  - `stage`: `stage_3` | `stage_5` | `stage_6`
  - `case_description`: одна строка, что демонстрирует фикстура
  - `expected_issues[]`:
    - `rule_id` или `rule_family` (например `AUTHORITY` или `AUTHORITY_001`)
    - `severity`: `high` | `medium` | `low`
    - `summary`: на что должен среагировать ревьюер/линтер

В Phase 1 фикстуры не используются для assertions поверх реального
ревьюера — есть только sanity-тест, что .md и .expected.json парсятся
(см. `tests/test_consistency_fixtures.py`). В Phase 2 фикстуры
становятся regression-набором для `review_artifact()`.

Список случаев соответствует
`docs/consistency_guards_proposal.md` § «Test fixtures (regression suite)».
