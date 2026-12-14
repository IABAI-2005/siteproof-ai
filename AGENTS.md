# Repository guidance

Before starting work, read `DECISIONS.md`, `specs/001-core-case-lifecycle/spec.md`, and `specs/001-core-case-lifecycle/tasks.md`. The rules in `.specify/memory/constitution.md` are binding and must not be broken; consult that file directly.

Run the full test suite with `python -m pytest`.

## Layout

- `app/`: application code, including agents, API, coordinator, domain, database, and ingestion.
- `tests/`: pytest suite.
- `data/`: seed project and evaluation datasets.
- `specs/001-core-case-lifecycle/`: feature specification, plan, contracts, and task list.
- `ui/` and `eval/`: user interface and evaluation harness.

Do not put secrets or model names in code.
