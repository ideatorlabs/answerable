from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from answerable.indexnow import (
    CONTENT_TYPE,
    DEFAULT_ENDPOINT,
    MAX_URLS,
    IndexNowRequest,
    generate_key,
    key_file_url,
    plan,
    submit,
    valid_key,
    verify_key_file,
)

KEY = "0123456789abcdef0123456789abcdef"


def client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def site(post_status: int = 200, key_text: str = KEY, key_status: int = 200) -> tuple[httpx.Client, list]:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.method == "GET":
            return httpx.Response(key_status, text=key_text)
        return httpx.Response(post_status)

    return client(handler), sent


@pytest.mark.parametrize(
    ("key", "ok"),
    [
        (KEY, True),
        ("abc-DEF-123", True),
        ("short", False),
        ("a" * 129, False),
        ("has space1", False),
        ("", False),
    ],
)
def test_valid_key(key: str, ok: bool) -> None:
    assert valid_key(key) is ok


def test_generate_key() -> None:
    key = generate_key()
    assert len(key) == 32 and valid_key(key) and key != generate_key()
    assert len(generate_key(9)) == 9
    with pytest.raises(ValueError):
        generate_key(7)


def test_plan_groups_by_host_dedupes_and_flags_bad_urls() -> None:
    urls = [
        "https://example.com/a",
        "https://example.com/a",
        "https://docs.example.com/b",
        "example.com/no-scheme",
        "ftp://example.com/c",
        "https://example.com/d",
    ]
    requests, findings = plan(urls, KEY)
    assert [(r.host, r.urls) for r in requests] == [
        ("example.com", ("https://example.com/a", "https://example.com/d")),
        ("docs.example.com", ("https://docs.example.com/b",)),
    ]
    assert [f.rule for f in findings] == ["indexnow.invalid-url", "indexnow.invalid-url"]
    assert requests[0].body() == {
        "host": "example.com",
        "key": KEY,
        "urlList": ["https://example.com/a", "https://example.com/d"],
    }
    text = requests[0].describe()
    assert text.startswith(f"POST {DEFAULT_ENDPOINT}\nContent-Type: {CONTENT_TYPE}\n\n")
    assert json.loads(text.split("\n\n", 1)[1])["host"] == "example.com"


def test_plan_batches_at_ten_thousand() -> None:
    urls = [f"https://example.com/p/{n}" for n in range(MAX_URLS + 5)]
    requests, _ = plan(urls, KEY)
    assert [len(r.urls) for r in requests] == [MAX_URLS, 5]


def test_plan_rejects_bad_key() -> None:
    requests, findings = plan(["https://example.com/"], "bad key")
    assert requests == [] and findings[0].rule == "indexnow.invalid-key" and findings[0].severity == "error"


def test_key_location_scope() -> None:
    loc = "https://example.com/keys/k.txt"
    requests, findings = plan(
        ["https://example.com/keys/page", "https://example.com/other", "https://docs.example.com/keys/x"],
        KEY,
        key_location=loc,
    )
    assert [r.urls for r in requests] == [("https://example.com/keys/page",)]
    assert requests[0].body()["keyLocation"] == loc
    assert [f.url for f in findings] == ["https://example.com/other", "https://docs.example.com/keys/x"]
    _, bad = plan(["https://example.com/"], KEY, key_location="/k.txt")
    assert bad[0].rule == "indexnow.key-location-scope"


def test_key_file_url() -> None:
    assert key_file_url("example.com", KEY) == f"https://example.com/{KEY}.txt"
    assert key_file_url("example.com", KEY, "https://example.com/k.txt") == "https://example.com/k.txt"


def test_dry_run_sends_nothing() -> None:
    c, sent = site()
    report = submit(["https://example.com/a"], KEY, client=c)
    assert sent == [] and report.findings == [] and report.checks == ["indexnow (dry run)"]


def test_submit_checks_key_file_then_posts() -> None:
    c, sent = site(200, key_text=f"﻿{KEY}\n")
    report = submit(["https://example.com/a", "https://example.com/b"], KEY, client=c, dry_run=False)
    assert [(r.method, str(r.url)) for r in sent] == [
        ("GET", f"https://example.com/{KEY}.txt"),
        ("POST", DEFAULT_ENDPOINT),
    ]
    post = sent[1]
    assert post.headers["content-type"] == CONTENT_TYPE
    assert json.loads(post.content) == {
        "host": "example.com",
        "key": KEY,
        "urlList": ["https://example.com/a", "https://example.com/b"],
    }
    assert [(f.rule, f.severity) for f in report.findings] == [("indexnow.submitted", "info")]
    assert "2 URLs for example.com" in report.findings[0].evidence


@pytest.mark.parametrize(
    ("status", "rule", "word"),
    [
        (202, "indexnow.submitted", "Accepted"),
        (400, "indexnow.rejected", "Bad request"),
        (403, "indexnow.rejected", "Forbidden"),
        (422, "indexnow.rejected", "Unprocessable"),
        (429, "indexnow.rate-limited", "Too many requests"),
    ],
)
def test_status_codes_map_to_plain_messages(status: int, rule: str, word: str) -> None:
    c, _ = site(status)
    report = submit(["https://example.com/a"], KEY, client=c, dry_run=False, verify_key=False)
    assert report.findings[0].rule == rule and report.findings[0].message.startswith(word)
    assert bool(report.findings[0].fix) is (status != 202)


def test_429_stops_further_batches_and_other_statuses_are_unverified() -> None:
    c, sent = site(429)
    urls = ["https://example.com/a", "https://docs.example.com/b"]
    report = submit(urls, KEY, client=c, dry_run=False, verify_key=False)
    assert len(sent) == 1 and "after HTTP 429" in report.unverified[0]
    c, _ = site(500)
    report = submit(urls[:1], KEY, client=c, dry_run=False, verify_key=False)
    assert report.findings == [] and "HTTP 500" in report.unverified[0]


def test_key_file_problems_block_sending() -> None:
    c, sent = site(key_status=404)
    report = submit(["https://example.com/a"], KEY, client=c, dry_run=False)
    assert [r.method for r in sent] == ["GET"]
    assert report.findings[0].rule == "indexnow.key-file" and report.findings[0].evidence == "HTTP 404"
    assert "not sent" in report.unverified[0]
    c, _ = site(key_text="something-else")
    problem = verify_key_file(
        c, IndexNowRequest(DEFAULT_ENDPOINT, "example.com", KEY, ("https://example.com/",))
    )
    assert problem is not None and problem.message == "The key file does not contain the key"


def test_network_error_on_post_is_unverified() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    report = submit(["https://example.com/a"], KEY, client=client(handler), dry_run=False, verify_key=False)
    assert "could not reach" in report.unverified[0]
