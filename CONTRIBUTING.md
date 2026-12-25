# Contributing

This repository is the record of a finished study, so its inputs and results are not open to change: `prompts/`, `casos/`, `data/catalogo.json`, the freeze files and `data/export/` must stay as they are. Fixes to the code, the tests and the documents are welcome.

## Setup

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format .
```

## Before you open a pull request

- The tests pass. They include the hashes of the frozen inputs and the numbers of the report. If one of those fails, the change altered the study.
- New behaviour has a test. No test calls a real model: `tests/engine_support.py` has a fake client.
- Code and commit messages are in English. The commands, the case files and what the agent and the customer say are in Brazilian Portuguese, with full accents.
- Names and structure explain the code, which has no comments.

To report a wrong number, open an issue with the table and the command that shows the difference.
