# Contributing to Answerable

Thanks for helping. Small, focused pull requests are the easiest to review and merge.

## Setup

```bash
uv venv --python 3.11 .venv
uv pip install -p .venv -e ".[dev]"
```

## Before you open a pull request

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pytest --cov
```

## Rules

- Tests never touch the real network. Use `httpx.MockTransport` or the in-process HTTP server fixtures.
- Every rule carries a source and the date that source was checked. A rule that rests on house practice says so
  and points at the method page. Don't add a rule you can't source.
- No scores. Checks return findings with evidence; anything a run couldn't check goes in "could not verify".
- **Crawler registry changes** (`src/answerable/data/bots.json`): link the vendor's own page, quote nothing you
  didn't read, and update `checked`. Third-party bot lists are not a source.
- Runtime dependencies stay at `httpx` (and `tomli` on Python 3.10). Parse HTML with the standard library.
- New behaviour needs a test, and user-facing changes need a line in `CHANGELOG.md`.
- No Contributor License Agreement or DCO sign-off is required. By contributing you agree that your contribution
  is licensed under the Apache License 2.0.
