from __future__ import annotations

import json
from pathlib import Path

from answerable.bots import RULES, Bot, Registry, access_matrix, check_bots, load_registry
from answerable.findings import Finding
from answerable.http import Fetched
from answerable.robots import RobotsTxt

DATA = Path(__file__).resolve().parents[1] / "src" / "answerable" / "data" / "bots.json"
URL = "https://www.example.com/robots.txt"


def rules(findings: list[Finding]) -> list[str]:
    return [f.rule for f in findings]


def test_registry_matches_the_data_file() -> None:
    registry = load_registry()
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    assert registry.checked == raw["checked"]
    assert [b.token for b in registry.bots] == [b["token"] for b in raw["bots"]]
    assert all(b.source.startswith("https://") for b in registry.bots)
    assert registry.get("gptbot") is not None and registry.get("gptbot").vendor == "OpenAI"  # type: ignore[union-attr]
    assert registry.get("NoSuchBot") is None


def test_every_rule_has_a_source_and_date() -> None:
    for severity, source, checked in RULES.values():
        assert severity in ("error", "warning", "info")
        assert source.startswith("https://") and checked == "2026-12-04"


def test_matrix_rows_say_which_line_decided() -> None:
    robots = RobotsTxt.parse(
        "User-agent: GPTBot\nUser-agent: CCBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    )
    rows = {r.bot.token: r for r in access_matrix(robots)}
    assert rows["GPTBot"].allowed is False
    assert rows["GPTBot"].decided_by == 'line 3 "Disallow: /" (User-agent: GPTBot)'
    assert rows["OAI-SearchBot"].allowed is True
    assert rows["OAI-SearchBot"].decided_by == 'line 6 "Allow: /" (User-agent: *)'
    assert rows["CCBot"].as_dict()["allowed"] is False
    assert len(rows) == len(load_registry().bots)


def test_search_blocked_is_a_warning_training_blocked_is_info() -> None:
    robots = RobotsTxt.parse(
        "User-agent: OAI-SearchBot\nDisallow: /\n\nUser-agent: GPTBot\nDisallow: /\n\n"
        "User-agent: ChatGPT-User\nDisallow: /\n\nUser-agent: Google-Extended\nDisallow: /\n",
        url=URL,
    )
    findings = check_bots(robots)
    search = [f for f in findings if f.rule == "robots.ai-search-blocked"]
    training = [f for f in findings if f.rule == "robots.training-blocked"]
    assert {f.severity for f in search} == {"warning"}
    assert {f.severity for f in training} == {"info"}
    by_token = {f.evidence.split(":")[0]: f for f in search + training}
    assert set(by_token) == {"OAI-SearchBot", "ChatGPT-User", "GPTBot", "Google-Extended"}
    assert "drop out of ChatGPT search answers" in by_token["OAI-SearchBot"].message
    assert "may not apply" in by_token["ChatGPT-User"].message
    assert "when a user asks" in by_token["ChatGPT-User"].message
    assert "OAI-SearchBot blocked" in by_token["GPTBot"].message
    assert "Googlebot allowed" in by_token["Google-Extended"].message
    assert by_token["GPTBot"].source == "https://developers.openai.com/api/docs/bots"
    assert all(f.url == URL and f.checked == "2026-12-04" for f in findings)


def test_ads_and_other_bots_do_not_raise_findings() -> None:
    robots = RobotsTxt.parse("User-agent: OAI-AdsBot\nUser-agent: GoogleOther\nDisallow: /\n")
    assert rules(check_bots(robots)) == ["robots.bot-unverified"]


def test_all_blocked() -> None:
    robots = RobotsTxt.parse("User-agent: *\nDisallow: /\n", url=URL)
    findings = check_bots(robots)
    assert rules(findings).count("robots.all-blocked") == 1
    blocked = next(f for f in findings if f.rule == "robots.all-blocked")
    assert blocked.severity == "error" and blocked.evidence == 'line 2 "Disallow: /" (User-agent: *)'
    # every search crawler without its own group is blocked too
    assert "robots.ai-search-blocked" in rules(findings)
    # a * group that only blocks a folder is not "all blocked"
    assert "robots.all-blocked" not in rules(check_bots(RobotsTxt.parse("User-agent: *\nDisallow: /x\n")))


def test_unreachable_and_missing() -> None:
    down = RobotsTxt.from_fetch(Fetched(url=URL, status=503, headers={}, text=""))
    findings = check_bots(down)
    assert rules(findings)[0] == "robots.unreachable"
    assert "robots.ai-search-blocked" not in rules(findings)  # one error, not one per crawler
    assert "503" in findings[0].evidence

    missing = RobotsTxt.from_fetch(Fetched(url=URL, status=404, headers={}, text=""))
    findings = check_bots(missing)
    assert rules(findings)[0] == "robots.missing"
    assert findings[0].severity == "info"
    assert "robots.ai-search-blocked" not in rules(findings)


def test_unverified_registry_entries() -> None:
    registry = Registry(
        checked="2026-12-04",
        note="",
        bots=(
            Bot(
                "SampleBot",
                "Sample",
                "search",
                "unstated",
                "Sample search",
                "https://bots.example.org/",
                None,
                "Re-check.",
            ),
        ),
    )
    findings = check_bots(RobotsTxt.parse(""), registry=registry)
    assert rules(findings) == ["robots.bot-unverified"]
    assert findings[0].evidence == "Re-check."
    assert findings[0].source == "https://bots.example.org/"


def test_path_argument() -> None:
    robots = RobotsTxt.parse("User-agent: PerplexityBot\nDisallow: /guides/\n")
    assert "robots.ai-search-blocked" not in rules(check_bots(robots, path="/"))
    findings = check_bots(robots, path="/guides/a")
    assert "robots.ai-search-blocked" in rules(findings)
    assert "/guides/a" in next(f for f in findings if f.rule == "robots.ai-search-blocked").message
