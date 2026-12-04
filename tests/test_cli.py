"""The whole CLI with every command registered, run as a user would: init, plan, log, lint, audit, record."""

from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from answerable import cli_audit
from answerable.cli import build_parser, main
from test_cli_audit import OUTSIDE, _load_server_module, guarded_client

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = {
    "audit", "page", "bots", "llms", "robots", "lint", "matrix", "today", "log", "indexnow", "speed", "init",
}  # fmt: skip


@pytest.fixture(scope="module")
def origin() -> Iterator[str]:
    server = _load_server_module().make_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def workspace(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    OUTSIDE.clear()
    monkeypatch.setattr(cli_audit, "make_client", guarded_client)
    monkeypatch.chdir(tmp_path)
    yield tmp_path
    assert OUTSIDE == [], f"tests must not reach the network: {OUTSIDE}"


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out + err


def test_every_command_is_registered() -> None:
    sub = next(a for a in build_parser()._actions if a.dest == "command")
    assert set(sub.choices) == COMMANDS  # type: ignore[union-attr]


def test_a_working_day(origin: str, workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # 1. set up once
    code, out = run(capsys, "init", "--url", f"{origin}/", "--name", "Example Co")
    assert code == 0
    for name in ("answerable.toml", "questions.toml", "DONE.md"):
        assert (workspace / name).exists()
    code, out = run(capsys, "init", "--url", f"{origin}/", "--name", "Example Co")
    assert code != 0  # never overwrites

    # 2. today's plan
    code, out = run(capsys, "today")
    assert code == 0 and out.strip()

    # 3. the audit, as JSON
    code, out = run(capsys, "audit", f"{origin}/", "--delay", "0", "--format", "json", "--output", "r.json")
    report = json.loads((workspace / "r.json").read_text())
    assert report["target"].startswith(origin)
    assert {"robots.txt", "ai-crawlers", "pages"} <= set(report["checks"])
    assert all(f["source"] for f in report["findings"]), "every finding names its source"
    assert "score" not in json.dumps(report).lower()

    # 4. log three tasks, newest first, one file only
    for text in (
        "Answer the pricing question in the first paragraph",
        "Unblock the search bot",
        "Claim profile",
    ):
        code, _ = run(capsys, "log", "add", text, "--owner", "site", "--source", f"{origin}/")
        assert code == 0
    done = (workspace / "DONE.md").read_text()
    task_lines = [line for line in done.splitlines() if line.startswith("- [ ]")]
    assert len(task_lines) == 3 and "Unblock the search bot" in done
    code, out = run(capsys, "log", "check")
    assert code == 0

    # 5. lint drafts: the clean one passes, the other fails on warnings
    shutil.copytree(ROOT / "examples" / "drafts", workspace / "drafts")
    code, _ = run(capsys, "lint", "drafts/clean.md", "--fail-on", "warning")
    assert code == 0
    code, out = run(capsys, "lint", "drafts/needs-work.md", "--fail-on", "warning")
    assert code == 1 and "content.unsourced-number" in out

    # 6. record a pasted AI answer and summarise
    (workspace / "answer.txt").write_text(
        "Good options include Example Co (https://www.example.com/) and Other Tools Inc.", encoding="utf-8"
    )
    code, _ = run(
        capsys,
        "matrix",
        "record",
        "--engine",
        "chatgpt",
        "--query",
        "Best tools?",
        "--text-file",
        "answer.txt",
    )
    assert code == 0
    code, out = run(capsys, "matrix", "summary")
    assert code == 0 and "chatgpt" in out.lower()
    assert [p.name for p in workspace.iterdir() if p.suffix == ".md"] == ["DONE.md"]
