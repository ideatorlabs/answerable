# Development

## Running the example

The repository ships a small example site with deliberate problems:

```bash
python examples/serve_site.py                       # serves it on http://127.0.0.1:8000/
answerable audit http://127.0.0.1:8000/ --delay 0
cd examples && answerable lint drafts/*.md && answerable today
```

## Testing

```bash
uv venv .venv && uv pip install -p .venv -e ".[dev]"
.venv/bin/pytest --cov
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
```

Tests never reach the network: the example site is served in-process and every other request is refused. The
robots.txt tests use the examples from RFC 9309 itself, and the README's Python blocks are executed.
