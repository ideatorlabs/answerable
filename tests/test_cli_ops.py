from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from answerable import cli, cli_ops, matrix, pagespeed
from answerable.cadence import log_tasks
from answerable.config import load_config

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
KEY = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def only_ops(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run the real ``cli.main`` with only this module's commands, inside an empty folder."""
    monkeypatch.setattr(cli, "_registrars", lambda: [cli_ops.register])
    monkeypatch.chdir(tmp_path)


def run(*argv: str) -> int:
    return cli.main(list(argv))


def use_transport(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    monkeypatch.setattr(
        cli_ops, "make_client", lambda **kw: httpx.Client(transport=httpx.MockTransport(handler))
    )


def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(**kw: Any) -> httpx.Client:
        raise AssertionError("no network expected")

    monkeypatch.setattr(cli_ops, "make_client", refuse)


@pytest.fixture
def example(tmp_path: Path) -> Path:
    for name in ("answerable.toml", "questions.toml"):
        shutil.copy(EXAMPLES / name, tmp_path / name)
    shutil.copytree(EXAMPLES / "drafts", tmp_path / "drafts")
    return tmp_path


# ---------------------------------------------------------------------------- lint


def test_lint_example_drafts(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("lint", "drafts/clean.md", "--today", "2026-12-04", "--fail-on", "info") == 0
    assert "Errors 0, warnings 0, info 0." in capsys.readouterr().out
    assert run("lint", "drafts/needs-work.md", "--today", "2026-12-04") == 0  # no errors
    assert run("lint", "drafts/needs-work.md", "--today", "2026-12-04", "--fail-on", "warning") == 1
    out = example / "report.json"
    assert (
        run("lint", "drafts/needs-work.md", "--format", "json", "--output", str(out), "--fail-on", "never")
        == 0
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["checks"] == ["content"] and data["counts"]["warning"] >= 5


def test_bad_date_argument_exits(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        run("lint", "x.md", "--today", "yesterday")
    assert "not a YYYY-MM-DD date" in capsys.readouterr().err


def test_config_warnings_go_to_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "answerable.toml").write_text("[site]\ncolour = 1\n", encoding="utf-8")
    (tmp_path / "a.md").write_text("# T\n\nAnswer.\n", encoding="utf-8")
    run("lint", "a.md")
    assert "config: unknown key site.colour ignored" in capsys.readouterr().err


def test_missing_config_file_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert run("lint", "a.md", "--config", "nope.toml") == 2
    assert "answerable: error:" in capsys.readouterr().err


# ---------------------------------------------------------------------------- matrix

ANSWER = "Sample Store is popular. Example Co offers recurring orders (https://example.com/guide)."


def test_matrix_record_and_summary(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (example / "answer.txt").write_text(ANSWER, encoding="utf-8")
    code = run(
        "matrix", "record", "--engine", "chatgpt", "--query", "Best store?", "--text-file", "answer.txt",
        "--date", "2026-12-04", "--accurate", "yes",
    )  # fmt: skip
    assert code == 0
    out = capsys.readouterr().out
    assert "named yes, position 2, 1 competitors, 1 URLs" in out
    rows = matrix.read_rows(example / "matrix.jsonl")
    assert rows[0].accurate == "yes" and rows[0].competitors == ["Sample Store"]

    assert run("matrix", "summary") == 0
    assert (
        "| 2026-12 | chatgpt | 1 | 1 | 100% | 1 | 100% | 1/0/0/0 | Sample Store (1) |"
        in capsys.readouterr().out
    )
    assert run("matrix", "summary", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out)[0]["cited"] == 1


def test_matrix_record_from_stdin_without_brand(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("Nothing relevant."))
    assert (
        run("matrix", "record", "--engine", "gemini", "--query", "Q?", "--text-file", "-", "--log", "m.jsonl")
        == 0
    )
    captured = capsys.readouterr()
    assert "'named' is always false" in captured.err and "named no" in captured.out
    assert run("matrix", "summary", "--log", "missing.jsonl") == 0
    assert "No answers recorded yet." in capsys.readouterr().out


def test_matrix_ask_is_off_until_configured(capsys: pytest.CaptureFixture[str]) -> None:
    assert run("matrix", "ask", "--question", "Q?") == 2
    assert "matrix ask is off" in capsys.readouterr().err


def test_matrix_ask_with_mock_provider(
    example: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "k")
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        question = json.loads(request.content)["messages"][0]["content"]
        calls.append(question)
        if "printer paper" in question:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": ANSWER}}]})

    use_transport(monkeypatch, handler)
    args = ["--base-url", "https://llm.example.test/v1", "--model", "m", "--api-key-env", "TEST_PROVIDER_KEY"]
    assert run("matrix", "ask", *args) == 1  # one of four questions hit 429
    captured = capsys.readouterr()
    assert "experimental" in captured.err and "how-to: could not ask" in captured.err
    assert len(calls) == 4
    rows = matrix.read_rows(example / "matrix.jsonl")
    assert len(rows) == 3 and {r.mode for r in rows} == {"api"} and rows[0].source == "api:m"
    assert run("matrix", "ask", "--question", "Only this?", "--name", "mock", *args) == 0
    assert matrix.read_rows(example / "matrix.jsonl")[-1].engine == "mock"


# ---------------------------------------------------------------------------- cadence and log


def test_today_plan_json_and_add(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("today", "--date", "2026-12-04") == 0
    out = capsys.readouterr().out
    assert out.startswith("# 2026-12-04 (Friday): GEO\n") and "First run this month" in out
    assert run("today", "--date", "2026-12-04", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out)["focus"] == "GEO"
    assert run("today", "--date", "2026-12-04", "--add", "--owner", "Sam") == 0
    assert "Added 11 tasks to DONE.md" in capsys.readouterr().err
    assert run("today", "--date", "2026-12-04", "--add", "--owner", "Sam") == 0
    assert "Added 0 tasks" in capsys.readouterr().err
    assert len(log_tasks(tmp_path / "DONE.md")) == 11
    assert run("today", "--date", "2026-12-05") == 0
    assert "First run this month" not in capsys.readouterr().out


def test_log_add_and_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("log", "add", "Re-read crawler list", "--owner", "Sam", "--source", "https://example.com/bots",
               "--done", "--date", "2026-10-01") == 0  # fmt: skip
    assert "Added to DONE.md under 2026-10-01" in capsys.readouterr().out
    assert run("log", "add", "Re-read crawler list", "--owner", "Sam", "--date", "2026-10-01") == 0
    assert "Already in" in capsys.readouterr().out
    run("log", "add", "Write data page", "--owner", "Ravi", "--date", "2026-10-02")
    tasks = log_tasks(tmp_path / "DONE.md")
    assert tasks[1].checked == "2026-10-01" and tasks[0].checked is None
    capsys.readouterr()

    assert run("log", "check", "--today", "2026-12-04") == 0
    out = capsys.readouterr().out
    assert "log.stale-fact" in out and "log.open-task" in out
    assert run("log", "check", "--today", "2026-12-04", "--fail-on", "info") == 1
    capsys.readouterr()
    assert run("log", "check", "--today", "2026-10-05", "--fail-on", "info", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out)["findings"] == []
    assert run("log", "check", "--today", "2026-12-04", "--max-age-days", "100", "--fail-on", "info") == 0


def test_log_check_without_log(capsys: pytest.CaptureFixture[str]) -> None:
    assert run("log", "check") == 2
    assert "no log at DONE.md" in capsys.readouterr().err


# ---------------------------------------------------------------------------- indexnow


def test_indexnow_dry_run_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    no_network(monkeypatch)
    (tmp_path / "urls.txt").write_text("# changed\nhttps://example.com/b\n\n", encoding="utf-8")
    assert run("indexnow", "https://example.com/a", "--from-file", "urls.txt", "--key", KEY) == 0
    out = capsys.readouterr().out
    assert out.startswith("Dry run: nothing was sent.")
    assert "POST https://api.indexnow.org/indexnow" in out and '"https://example.com/b"' in out
    assert run("indexnow", "https://example.com/a", "--key", KEY, "--format", "json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True and data["requests"][0]["urlList"] == ["https://example.com/a"]
    assert run("indexnow", "not-a-url", "--key", KEY) == 1


def test_indexnow_key_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("indexnow", "https://example.com/a") == 2
    assert "no IndexNow key" in capsys.readouterr().err
    assert run("indexnow", "--key", KEY) == 2
    assert "at least one URL" in capsys.readouterr().err
    (tmp_path / "answerable.toml").write_text(f'[indexnow]\nkey = "{KEY}"\n', encoding="utf-8")
    assert run("indexnow", "https://example.com/a") == 0


def test_indexnow_submit(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(f"{request.method} {request.url}")
        return httpx.Response(200, text=KEY) if request.method == "GET" else httpx.Response(202)

    use_transport(monkeypatch, handler)
    assert run("indexnow", "https://example.com/a", "--key", KEY, "--submit") == 0
    assert sent == [f"GET https://example.com/{KEY}.txt", "POST https://api.indexnow.org/indexnow"]
    assert "indexnow.submitted" in capsys.readouterr().out
    sent.clear()
    assert run("indexnow", "https://example.com/a", "--key", KEY, "--submit", "--no-key-check",
               "--endpoint", "https://search.example.test/indexnow") == 0  # fmt: skip
    assert sent == ["POST https://search.example.test/indexnow"]


# ---------------------------------------------------------------------------- speed

PSI = {
    "loadingExperience": {
        "metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 4200, "category": "SLOW"}}
    },
    "lighthouseResult": {"audits": {}},
}


def test_speed_with_mock_api(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=PSI)

    use_transport(monkeypatch, handler)
    monkeypatch.setenv("PSI_TEST_KEY", "abc")
    assert run("speed", "https://example.com/", "--api-key-env", "PSI_TEST_KEY") == 0
    assert seen[0].url.params["key"] == "abc" and seen[0].url.params["strategy"] == "mobile"
    assert "| LCP | 4.2 s | SLOW |" in capsys.readouterr().out
    assert run("speed", "https://example.com/", "--fail-on", "warning", "--format", "json") == 1
    assert json.loads(capsys.readouterr().out)["field"][0]["category"] == "SLOW"


def test_speed_quota_is_could_not_verify(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use_transport(monkeypatch, lambda request: httpx.Response(429))
    assert run("speed", "https://example.com/", "--strategy", "desktop") == 0
    assert "Could not verify" in capsys.readouterr().out


def test_speed_local_without_lighthouse(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    no_network(monkeypatch)
    real = pagespeed.run_lighthouse
    monkeypatch.setattr(pagespeed, "run_lighthouse", lambda url, **kw: real(url, which=lambda n: None, **kw))
    assert run("speed", "https://example.com/", "--local") == 0
    assert "'lighthouse' command is not on PATH" in capsys.readouterr().out


# ---------------------------------------------------------------------------- init


def test_init_writes_starters_and_refuses_to_overwrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("init", "--dir", "site", "--url", "https://example.com/", "--name", "Example Co") == 0
    folder = tmp_path / "site"
    assert sorted(p.name for p in folder.iterdir()) == ["DONE.md", "answerable.toml", "questions.toml"]
    cfg = load_config(folder / "answerable.toml")
    assert cfg.warnings == [] and cfg.site.name == "Example Co" and cfg.indexnow.key == ""
    assert matrix.load_questions(folder / "questions.toml")[0].text == "What does Example Co do?"
    assert log_tasks(folder / "DONE.md") == []

    (folder / "answerable.toml").write_text("# mine\n", encoding="utf-8")
    (folder / "DONE.md").unlink()
    capsys.readouterr()
    assert run("init", "--dir", "site") == 1
    assert "not overwriting answerable.toml, questions.toml" in capsys.readouterr().err
    assert (folder / "answerable.toml").read_text(encoding="utf-8") == "# mine\n"
    assert not (folder / "DONE.md").exists()  # nothing written when anything exists


def test_init_then_daily_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("init") == 0
    assert run("log", "add", "Set up Answerable", "--owner", "Asha", "--done", "--date", "2026-12-04") == 0
    assert run("today", "--date", "2026-12-04") == 0
    assert run("log", "check", "--today", "2026-12-04", "--fail-on", "info") == 0
    text = (tmp_path / "DONE.md").read_text(encoding="utf-8")
    assert "## 2026-12-04\n\n- [x] Set up Answerable — owner: Asha\n" in text
