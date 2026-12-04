"""RFC 9309 parser tests. Cases come from the RFC's own examples (sections 2.2.1-2.2.3, 2.3.1 and 5)."""

from __future__ import annotations

import pytest

from answerable.http import Fetched
from answerable.robots import MAX_BYTES, RobotsTxt, normalize, path_of, product_token

# RFC 9309 section 5.1, verbatim.
SIMPLE = """\
User-Agent: *
Disallow: *.gif$
Disallow: /example/
Allow: /publications/

User-Agent: foobot
Disallow:/
Allow:/example/page.html
Allow:/example/allowed.gif

User-Agent: barbot
User-Agent: bazbot
Disallow: /example/page.html

User-Agent: quxbot

EOF
"""


@pytest.mark.parametrize(
    ("token", "path", "allowed"),
    [
        # the * group: everyone without a group of their own
        ("otherbot", "/", True),
        ("otherbot", "/example/", False),
        ("otherbot", "/example/page.html", False),
        ("otherbot", "/images/logo.gif", False),  # *.gif$ (the * crosses slashes)
        ("otherbot", "/images/logo.gif?v=2", True),  # $ anchors the end
        ("otherbot", "/publications/", True),
        ("otherbot", "/publications/report.gif", True),  # /publications/ (14 octets) beats *.gif$ (6)
        # foobot: only two paths
        ("foobot", "/", False),
        ("foobot", "/example/page.html", True),
        ("foobot", "/example/allowed.gif", True),
        ("foobot", "/example/other.html", False),
        # barbot and bazbot share one group (consecutive user-agent lines)
        ("barbot", "/example/page.html", False),
        ("bazbot", "/example/page.html", False),
        ("barbot", "/example/", True),
        ("bazbot", "/images/logo.gif", True),  # their group replaces *, so *.gif$ does not apply
        # quxbot: an empty group at the end allows everything
        ("quxbot", "/example/", True),
        ("quxbot", "/anything.gif", True),
        # tokens are matched case-insensitively
        ("FOOBOT", "/", False),
        ("FooBot", "/example/page.html", True),
        ("BarBot", "/example/page.html", False),
    ],
)
def test_rfc_simple_example(token: str, path: str, allowed: bool) -> None:
    assert RobotsTxt.parse(SIMPLE).allowed(token, path) is allowed


def test_rfc_longest_match() -> None:
    # RFC 9309 section 5.2
    robots = RobotsTxt.parse(
        "User-Agent: foobot\nAllow: /example/page/\nDisallow: /example/page/disallowed.gif\n"
    )
    assert robots.allowed("foobot", "/example/page/disallowed.gif") is False
    assert robots.allowed("foobot", "/example/page/allowed.gif") is True
    decision = robots.decide("foobot", "/example/page/disallowed.gif")
    assert decision.rule is not None and decision.rule.line == 3


@pytest.mark.parametrize(
    ("rules", "path", "allowed", "deciding_line"),
    [
        # allow wins a tie between equivalent rules, whatever the order
        ("Disallow: /page\nAllow: /page", "/page", True, 3),
        ("Allow: /page\nDisallow: /page", "/page", True, 2),
        # same length, different patterns: still a tie, allow wins
        ("Disallow: /a*c\nAllow: /ab*", "/abc", True, 3),
        # longest pattern wins, not first match (urllib.robotparser would say allowed here)
        ("Allow: /\nDisallow: /private", "/private/x", False, 3),
        ("Disallow: /private\nAllow: /private/open", "/private/open/doc", True, 3),
        # matching is case-sensitive and starts at the first octet
        ("Disallow: /Private", "/private", True, None),
        ("Disallow: /private", "/x/private", True, None),
        # * matches any sequence, including none and slashes
        ("Disallow: /*.php", "/index.php", False, 2),
        ("Disallow: /*.php", "/a/b/c.php?x=1", False, 2),
        ("Disallow: /fish*", "/fish", False, 2),
        ("Disallow: /fish*", "/fishheads/catfish.php", False, 2),
        ("Disallow: /**/x", "/a/x", False, 2),
        # $ anchors the end; only at the end is it special
        ("Disallow: /*.php$", "/filename.php", False, 2),
        ("Disallow: /*.php$", "/filename.php?parameters", True, None),
        ("Disallow: /*.php$", "/filename.php/", True, None),
        ("Disallow: /fish$", "/fish", False, 2),
        ("Disallow: /fish$", "/fishes", True, None),
        ("Disallow: /a$b", "/a$b", False, 2),
        # queries are part of what rules match
        ("Disallow: /search?q=", "/search?q=shoes", False, 2),
        ("Disallow: /search?q=", "/search", True, None),
        # an empty Disallow matches nothing
        ("Disallow:", "/anything", True, None),
        # a pattern that is not a path never matches a path
        ("Disallow: private", "/private", True, None),
    ],
)
def test_matching(rules: str, path: str, allowed: bool, deciding_line: int | None) -> None:
    robots = RobotsTxt.parse(f"User-agent: testbot\n{rules}\n")
    decision = robots.decide("testbot", path)
    assert decision.allowed is allowed
    assert (decision.rule.line if decision.rule else None) == deciding_line


def test_merged_groups() -> None:
    # RFC 9309 figure 2: groups naming the same token merge
    text = (
        "user-agent: ExampleBot\ndisallow: /foo\ndisallow: /bar\n\nuser-agent: ExampleBot\ndisallow: /baz\n"
    )
    robots = RobotsTxt.parse(text)
    group = robots.group_for("examplebot")
    assert group is not None and not group.fallback
    assert [r.pattern for r in group.rules] == ["/foo", "/bar", "/baz"]
    assert group.agents == ["ExampleBot"]
    assert not robots.allowed("ExampleBot", "/baz/1")


def test_star_fallback_and_no_group() -> None:
    # RFC 9309 figure 3
    robots = RobotsTxt.parse(
        "user-agent: *\ndisallow: /foo\ndisallow: /bar\n\nuser-agent: BazBot\ndisallow: /baz\n"
    )
    group = robots.group_for("ExampleBot")
    assert group is not None and group.fallback and group.agents == ["*"]
    assert not robots.allowed("ExampleBot", "/foo")
    assert robots.allowed("ExampleBot", "/baz")
    # no matching group and no * group: allowed
    only_baz = RobotsTxt.parse("user-agent: BazBot\ndisallow: /\n")
    assert only_baz.group_for("ExampleBot") is None
    decision = only_baz.decide("ExampleBot", "/")
    assert decision.allowed and "no * group" in decision.explain()
    # no groups at all
    assert RobotsTxt.parse("").allowed("ExampleBot", "/x")


def test_consecutive_user_agent_lines_share_rules() -> None:
    text = "User-agent: GPTBot\nUser-agent: CCBot\nDisallow: /\n\nUser-agent: OtherBot\nDisallow: /x\n"
    robots = RobotsTxt.parse(text)
    assert not robots.allowed("GPTBot", "/")
    assert not robots.allowed("ccbot", "/page")
    assert robots.allowed("OtherBot", "/")
    assert len(robots.groups) == 2


def test_user_agent_after_rule_starts_new_group() -> None:
    robots = RobotsTxt.parse("User-agent: a\nDisallow: /x\nUser-agent: b\nDisallow: /y\n")
    assert robots.allowed("a", "/y") and not robots.allowed("a", "/x")
    assert robots.allowed("b", "/x") and not robots.allowed("b", "/y")
    # an empty Disallow is still a rule line, so the next user-agent line starts a new group
    robots = RobotsTxt.parse("User-agent: a\nDisallow:\nUser-agent: b\nDisallow: /\n")
    assert robots.allowed("a", "/") and not robots.allowed("b", "/")


def test_other_records_do_not_end_a_group() -> None:
    text = (
        "User-agent: a\nSitemap: https://www.example.com/s.xml\nUser-agent: b\nCrawl-delay: 5\nDisallow: /\n"
    )
    robots = RobotsTxt.parse(text)
    assert not robots.allowed("a", "/") and not robots.allowed("b", "/")
    assert robots.sitemaps == ["https://www.example.com/s.xml"]


def test_rules_before_first_group_are_ignored() -> None:
    robots = RobotsTxt.parse("Disallow: /\nAllow: /x\n\nUser-agent: a\nDisallow: /private\n")
    assert robots.allowed("a", "/") and robots.allowed("other", "/")
    assert robots.ignored_rules == [1, 2]


def test_comments_case_insensitive_keys_and_line_endings() -> None:
    text = "﻿# comment\r\nUSER-AGENT: a # trailing\r\nDISALLOW: /p # why\rallow: /p/ok\n"
    robots = RobotsTxt.parse(text)
    assert not robots.allowed("a", "/p/no")
    assert robots.allowed("a", "/p/ok")
    assert robots.groups[0].rules[0].text == "Disallow: /p"


def test_product_token_from_user_agent_value() -> None:
    assert product_token("Googlebot/2.1") == "googlebot"
    assert product_token("*") == "*"
    assert product_token("  Example_Bot-2 ") == "example_bot-"
    assert product_token("/odd") == "/odd"
    robots = RobotsTxt.parse("User-agent: Googlebot/2.1 (+http://www.google.com/bot.html)\nDisallow: /\n")
    assert not robots.allowed("googlebot", "/")


def test_robots_txt_is_always_allowed() -> None:
    robots = RobotsTxt.parse("User-agent: *\nDisallow: /\n")
    assert robots.allowed("any", "/robots.txt")
    assert not robots.allowed("any", "/robots.txt.bak")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # RFC 9309 figure 4
        ("/foo/bar?baz=quz", "/foo/bar?baz=quz"),
        ("/foo/bar/ツ", "/foo/bar/%E3%83%84"),
        ("/foo/bar/%E3%83%84", "/foo/bar/%E3%83%84"),
        ("/foo/bar/%e3%83%84", "/foo/bar/%E3%83%84"),
        ("/foo/bar/%62%61%7A", "/foo/bar/baz"),
        # reserved characters stay encoded
        ("/a%2Fb", "/a%2Fb"),
        ("/a b", "/a%20b"),
        ("/100%", "/100%"),
    ],
)
def test_percent_encoding(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_percent_encoded_rules_match_decoded_paths() -> None:
    robots = RobotsTxt.parse("User-agent: *\nDisallow: /foo/bar/%62%61%7A\nDisallow: /ツ\n")
    assert not robots.allowed("x", "/foo/bar/baz")
    assert not robots.allowed("x", "/%E3%83%84/page")
    # RFC 9309 figure 6: special characters matched verbatim are percent-encoded in the rule
    robots = RobotsTxt.parse("User-agent: *\nDisallow: /path/file-with-a-%2A.html\nDisallow: /path/foo-%24\n")
    assert not robots.allowed("x", "https://www.example.com/path/file-with-a-*.html")
    assert robots.allowed("x", "/path/file-with-a-b.html")
    assert not robots.allowed("x", "https://www.example.com/path/foo-$")


def test_path_of() -> None:
    assert path_of("https://www.example.com") == "/"
    assert path_of("https://www.example.com/a/b?c=1#frag") == "/a/b?c=1"
    assert path_of("page#frag") == "/page"
    assert path_of("/x") == "/x"


@pytest.mark.parametrize(
    ("status", "error", "mode", "allowed"),
    [
        (200, "", "rules", False),
        (404, "", "allow-all", True),
        (410, "", "allow-all", True),
        (403, "", "allow-all", True),
        (301, "", "allow-all", True),
        (500, "", "disallow-all", False),
        (503, "", "disallow-all", False),
        (0, "ConnectError: refused", "disallow-all", False),
        (0, "TooManyRedirects: Exceeded maximum allowed redirects.", "allow-all", True),
    ],
)
def test_fetch_status_semantics(status: int, error: str, mode: str, allowed: bool) -> None:
    fetched = Fetched(
        url="https://www.example.com/robots.txt",
        status=status,
        headers={},
        text="User-agent: *\nDisallow: /\n",
        error=error,
    )
    robots = RobotsTxt.from_fetch(fetched)
    assert robots.mode == mode
    assert robots.allowed("anybot", "/page") is allowed
    decision = robots.decide("anybot", "/page")
    if mode != "rules":
        assert decision.rule is None and decision.explain() == robots.reason


def test_parse_limit() -> None:
    filler = "# " + "x" * 1000 + "\n"
    text = "User-agent: *\n" + filler * (MAX_BYTES // len(filler) + 5) + "Disallow: /\n"
    robots = RobotsTxt.parse(text)
    assert robots.truncated
    assert robots.allowed("x", "/")  # the rule past 500 KiB is not read
    assert not RobotsTxt.parse("User-agent: *\nDisallow: /\n").truncated


def test_decision_explains_the_rule() -> None:
    robots = RobotsTxt.parse("User-agent: GPTBot\nUser-agent: CCBot\nDisallow: /\n")
    explanation = robots.decide("ccbot", "/x").explain()
    assert explanation == 'line 3 "Disallow: /" (User-agent: CCBot)'
    assert robots.decide("other", "/").explain() == "no group names other and there is no * group"
    star = RobotsTxt.parse("User-agent: *\nDisallow: /x\n").decide("other", "/")
    assert star.allowed and star.explain() == "no rule in User-agent: * matches"
