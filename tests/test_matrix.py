from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from answerable.matrix import (
    MatrixRow,
    Provider,
    ProviderError,
    Question,
    append_rows,
    ask,
    extract_urls,
    host_matches,
    load_questions,
    parse_questions,
    read_rows,
    record_from_text,
    summary,
    summary_markdown,
)

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
BRAND = ["Example Co", "ExampleCo"]
RIVALS = ["Sample Store", "Demo Supplies"]
OWN = ["example.com"]
DAY = date(2026, 12, 4)

ANSWER = """For office paper in bulk, **Sample Store** is a common pick. Another option is example co, which
offers recurring orders ([guide](https://example.com/guides/recurring-orders)). Demo Supplies is cheaper for
single packs.

Sources:
[1]: https://news.example.org/office-supplies-2026.
[2] https://en.wikipedia.org/wiki/Paper_(material)
<https://docs.example.com/setup>
"""


def test_record_from_text_reads_names_positions_and_urls() -> None:
    row = record_from_text(
        ANSWER,
        brand_aliases=BRAND,
        competitors=RIVALS,
        own_domains=OWN,
        engine="chatgpt",
        query="Which store is good for office paper in bulk?",
        day=DAY,
    )
    assert row.named is True
    assert row.position == 2
    assert row.competitors == ["Sample Store", "Demo Supplies"]
    assert row.cited_urls == [
        "https://example.com/guides/recurring-orders",
        "https://news.example.org/office-supplies-2026",
        "https://en.wikipedia.org/wiki/Paper_(material)",
        "https://docs.example.com/setup",
    ]
    assert row.described == "Another option is example co, which offers recurring orders (guide)."
    assert (row.date, row.engine, row.mode, row.source, row.accurate) == (
        "2026-12-04",
        "chatgpt",
        "chat",
        "manual",
        "unknown",
    )


def test_brand_in_url_only_is_not_named_and_alias_must_be_a_whole_word() -> None:
    row = record_from_text(
        "Try https://exampleco.example.net/a or Example Corp. ExampleCorp is unrelated.",
        brand_aliases=["ExampleCo", "Example Co"],
        competitors=RIVALS,
        own_domains=OWN,
        day=DAY,
    )
    assert row.named is False and row.position is None and row.described == ""
    assert row.competitors == []


def test_position_counts_competitors_named_before_the_brand() -> None:
    text = "Demo Supplies and Sample Store lead. EXAMPLECO follows. Sample Store again."
    row = record_from_text(text, brand_aliases=BRAND, competitors=RIVALS, day=DAY)
    assert row.position == 3
    assert row.competitors == ["Demo Supplies", "Sample Store"]
    first = record_from_text("ExampleCo first, then Sample Store.", brand_aliases=BRAND, competitors=RIVALS)
    assert first.position == 1


def test_competitor_aliases_and_brand_listed_as_competitor() -> None:
    comps = {"Sample Store": ["SampleStore", "sample-store"], "Example Co": []}
    row = record_from_text("Use samplestore, or example co.", brand_aliases=BRAND, competitors=comps, day=DAY)
    assert row.competitors == ["Sample Store"]
    assert row.position == 2


def test_own_domain_bare_mentions_are_cited() -> None:
    text = "See example.com/pricing or www.example.com for details. Not notexample.com or a@example.com."
    row = record_from_text(text, brand_aliases=BRAND, own_domains=["https://www.example.com/"], day=DAY)
    assert row.cited_urls == ["example.com/pricing", "www.example.com"]


def test_extract_urls_handles_markdown_titles_trailing_punctuation_and_duplicates() -> None:
    text = (
        '[a](https://example.com/a "Title") and (see https://example.com/b), then https://example.com/a; '
        "also <https://example.com/c>. Done: https://example.com/d!"
    )
    assert extract_urls(text) == [
        "https://example.com/a",
        "https://example.com/b",
        "https://example.com/c",
        "https://example.com/d",
    ]


def test_host_matches() -> None:
    assert host_matches("https://docs.example.com/x", ["example.com"])
    assert host_matches("example.com/guide", ["example.com"])
    assert not host_matches("https://example.com.evil.test/", ["example.com"])
    assert not host_matches("https://notexample.com/", ["example.com"])


# ---------------------------------------------------------------------------- rows on disk


def test_rows_round_trip_and_append_without_trailing_newline(tmp_path: Path) -> None:
    log = tmp_path / "matrix.jsonl"
    row = MatrixRow(date="2026-12-04", engine="perplexity", query="Q?", named=True, position=1)
    assert append_rows(log, []) == 0 and not log.exists()
    assert append_rows(log, [row]) == 1
    log.write_text(log.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
    append_rows(log, [row])
    log.write_text(log.read_text(encoding="utf-8") + "\n\n", encoding="utf-8")
    rows = read_rows(log)
    assert rows == [row, row]


def test_bad_rows_name_the_line(tmp_path: Path) -> None:
    log = tmp_path / "m.jsonl"
    good = json.dumps({"date": "2026-12-04", "engine": "e", "query": "q", "extra": 1})
    log.write_text(good + "\n[1]\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"m.jsonl:2"):
        read_rows(log)
    log.write_text('{"date": "2026-12-04", "engine": "e"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="missing 'query'"):
        read_rows(log)
    with pytest.raises(ValueError, match="accurate"):
        MatrixRow(date="2026-12-04", engine="e", query="q", accurate="maybe")
    with pytest.raises(ValueError):
        MatrixRow(date="04/12/2026", engine="e", query="q")


# ---------------------------------------------------------------------------- questions


def test_example_question_set_loads() -> None:
    qs = load_questions(EXAMPLES / "questions.toml")
    assert [q.id for q in qs] == ["what-is", "best-for", "compare", "how-to"]
    assert qs[0] == Question("what-is", "What does Example Co do?", language="en")


def test_question_variants_and_errors() -> None:
    qs = parse_questions({"questions": ["  First?  "], "question": [{"text": "Second?"}]})
    assert [(q.id, q.text) for q in qs] == [("q1", "First?"), ("q2", "Second?")]
    with pytest.raises(ValueError, match="needs a text"):
        parse_questions({"question": [{"id": "x"}]})
    with pytest.raises(ValueError, match="used twice"):
        parse_questions({"question": [{"id": "a", "text": "A"}, {"id": "a", "text": "B"}]})
    with pytest.raises(ValueError, match="list of strings"):
        parse_questions({"questions": [1]})
    with pytest.raises(ValueError, match="must be a list"):
        parse_questions({"questions": "one"})


# ---------------------------------------------------------------------------- summary


def _row(
    day: str, engine: str, named: bool, urls: list[str], comps: list[str], accurate: str = "yes"
) -> MatrixRow:
    return MatrixRow(
        date=day,
        engine=engine,
        query="q",
        named=named,
        position=1 if named else None,
        cited_urls=urls,
        competitors=comps,
        accurate=accurate,
    )


def test_summary_counts_and_rates_per_engine_and_month() -> None:
    rows = [
        _row("2026-11-03", "chatgpt", True, ["https://example.com/a"], ["Sample Store"]),
        _row(
            "2026-11-10",
            "chatgpt",
            False,
            ["https://other.example.org/"],
            ["Sample Store", "Demo Supplies"],
            "no",
        ),
        _row("2026-11-17", "chatgpt", True, [], ["Demo Supplies", "Demo Supplies"], "partly"),
        _row("2026-11-24", "chatgpt", True, ["docs.example.com/x"], []),
        _row("2026-12-01", "chatgpt", True, [], []),
        _row("2026-11-05", "perplexity", False, [], [], "unknown"),
        _row("2026-11-05", "", False, [], []),
    ]
    stats = summary(rows, own_domains=OWN)
    assert [(s.month, s.engine) for s in stats] == [
        ("2026-12", "chatgpt"),
        ("2026-11", "chatgpt"),
        ("2026-11", "perplexity"),
        ("2026-11", "unknown"),
    ]
    nov = stats[1]
    assert (nov.asked, nov.named, nov.cited) == (4, 3, 2)
    assert nov.named_rate == 0.75 and nov.cited_rate == 0.5
    assert nov.accurate == {"yes": 2, "no": 1, "partly": 1, "unknown": 0}
    assert nov.competitors == [("Demo Supplies", 2), ("Sample Store", 2)]
    d = nov.to_dict()
    assert d["named_rate"] == 0.75 and d["competitors"][0] == {"name": "Demo Supplies", "count": 2}
    assert "score" not in json.dumps(d)


def test_summary_without_own_domains_says_not_applicable() -> None:
    stats = summary([_row("2026-11-03", "gemini", True, ["https://example.com/"], [])])
    assert stats[0].cited is None and stats[0].cited_rate is None
    table = summary_markdown(stats)
    assert "| 2026-11 | gemini | 1 | 1 | 100% | n/a | n/a | 1/0/0/0 | none |" in table
    assert summary_markdown([]) == "No answers recorded yet.\n"
    assert summary([]) == []


def test_summary_markdown_with_cited_counts() -> None:
    stats = summary(
        [_row("2026-11-03", "copilot", False, ["https://example.com/"], ["Sample Store"])], own_domains=OWN
    )
    assert "| 0% | 1 | 100% |" in summary_markdown(stats)
    assert "Sample Store (1)" in summary_markdown(stats)


# ---------------------------------------------------------------------------- ask (experimental)

PROVIDER = Provider(
    base_url="https://llm.example.test/v1/", model="test-model", api_key_env="TEST_KEY", name="mock"
)


def _client(handler: object) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


def test_ask_posts_chat_completion_and_records_api_row() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        reply = {
            "choices": [
                {
                    "message": {
                        "content": [{"type": "text", "text": "Sample Store or Example Co (example.com)."}],
                        "annotations": [
                            {"type": "url_citation", "url_citation": {"url": "https://example.com/guide"}},
                            "ignored",
                        ],
                    }
                }
            ],
            "citations": ["https://news.example.org/a", 5],
        }
        return httpx.Response(200, json=reply)

    with _client(handler) as client:
        row = ask(
            "Best store?",
            PROVIDER,
            client=client,
            brand_aliases=BRAND,
            competitors=RIVALS,
            own_domains=OWN,
            day=DAY,
            env={"TEST_KEY": "secret-value"},
        )
    assert seen["url"] == "https://llm.example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer secret-value"
    assert seen["body"] == {"model": "test-model", "messages": [{"role": "user", "content": "Best store?"}]}
    assert (row.mode, row.source, row.engine, row.named, row.position) == ("api", "api:mock", "mock", True, 2)
    assert row.cited_urls == ["example.com", "https://news.example.org/a", "https://example.com/guide"]


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (429, {"error": "quota"}, "429"),
        (500, {}, "HTTP 500"),
        (503, {}, "HTTP 503"),
        (401, {}, "HTTP 401"),
        (200, {"choices": []}, "unexpected reply"),
        (200, None, "unexpected reply"),
    ],
)
def test_ask_errors_become_provider_errors(status: int, body: object, message: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if body is None:
            return httpx.Response(status, text="not json")
        return httpx.Response(status, json=body)

    with _client(handler) as client, pytest.raises(ProviderError, match=message):
        ask("Q?", PROVIDER, client=client, env={"TEST_KEY": "k"})


def test_ask_network_error_and_missing_key_and_config() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with _client(boom) as client, pytest.raises(ProviderError, match="could not reach"):
        ask("Q?", PROVIDER, client=client, env={"TEST_KEY": "k"})
    with pytest.raises(ProviderError, match="TEST_KEY is not set"):
        ask("Q?", PROVIDER, env={})
    with pytest.raises(ProviderError, match="base_url and model"):
        ask("Q?", Provider(base_url="", model=""))


def test_ask_without_key_env_and_own_client(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"choices": [{"message": {"content": None}}]})

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler)))
    row = ask("Q?", Provider(base_url="http://127.0.0.1:9/v1", model="m"), day=DAY)
    assert (row.engine, row.source, row.named) == ("m", "api:m", False)
