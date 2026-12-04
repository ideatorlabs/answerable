"""Every Python block in the README runs, offline, and prints what the README implies."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def python_blocks() -> list[str]:
    return re.findall(r"```python\n(.*?)```", (ROOT / "README.md").read_text(encoding="utf-8"), flags=re.S)


def test_readme_blocks_run(capsys: pytest.CaptureFixture[str]) -> None:
    blocks = python_blocks()
    assert len(blocks) == 2
    for block in blocks:
        exec(compile(block, "README.md", "exec"), {"__name__": "readme"})
    out = capsys.readouterr().out
    assert "GPTBot          training   allowed=False" in out
    assert "OAI-SearchBot   search     allowed=True" in out
    assert "ChatGPT-User" in out and "/drafts/" not in out.split("ChatGPT-User")[1].splitlines()[0]
    assert "content.unsourced-number pricing.md:3" in out


def test_readme_counts_match_the_registry() -> None:
    import json

    count = len(json.loads((ROOT / "src/answerable/data/bots.json").read_text())["bots"])
    assert f"which of {count} AI agents" in (ROOT / "README.md").read_text(encoding="utf-8")
