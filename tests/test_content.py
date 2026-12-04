from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from answerable.config import ContentConfig
from answerable.content import (
    RULES,
    lint_file,
    lint_paths,
    lint_text,
    parse_draft,
    parse_html,
    parse_markdown,
    split_sentences,
)

TODAY = date(2026, 12, 4)
EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "drafts"


def rules(findings: list) -> list[str]:
    return [f.rule for f in findings]


def lint(text: str, **kw: object) -> list:
    kw.setdefault("today", TODAY)
    return lint_text(text, **kw)  # type: ignore[arg-type]


DATED = "---\ndate: 2026-11-01\n---\n"


def body(text: str) -> str:
    return DATED + "# Title here\n\nShort answer first. It is done.\n\n" + text


# ---------------------------------------------------------------------------- unsourced numbers


@pytest.mark.parametrize(
    "sentence",
    [
        "We started in 2019 and moved offices in 2024.",
        "Version 3.11 shipped on 2026-11-02 with fixes.",
        "Python 3.10, 3.11 and 3.12 are supported.",
        "Call us on +1 555 0100 or 555-0199 any weekday.",
        "The meeting is on 4 December 2026 at 10:30.",
        "Run `pytest --cov-fail-under=90%` before you push.",
        "See [the report](https://example.com/report-50%25-off) for details.",
        "Chapter 3 takes about 10 minutes to read.",
        "Upgrade to version 2 in 2025 when you are ready.",
        "Open https://example.com/pricing?discount=20% to compare plans.",
        "Order 3 boxes and 12 pens for each desk.",
        "Ask the team three times a week how stock looks.",
    ],
)
def test_ordinary_numbers_do_not_trip(sentence: str) -> None:
    assert "content.unsourced-number" not in rules(lint(body(sentence)))
    assert "content.no-sources" not in rules(lint(body(sentence)))


@pytest.mark.parametrize(
    ("sentence", "seen"),
    [
        ("About 40% of teams skip the checklist.", "40%"),
        ("Bulk orders save 12.5 percent on average.", "12.5 percent"),
        ("A pallet costs $450 delivered.", "$450"),
        ("Plans start at €9 a month.", "€9"),
        ("The kit costs 1,200 dollars in total.", "1,200 dollars"),
        ("Teams are 3 times more likely to finish.", "3 times more"),
        ("They saw a 2x increase in replies.", "2x increase"),
        ("3 in every 100 offices run out each month.", "3 in every 100"),
        ("4 out of 5 owners reorder monthly.", "4 out of 5"),
        ("1 in 3 shoppers compare prices first.", "1 in 3 shoppers"),
    ],
)
def test_statistics_need_a_source(sentence: str, seen: str) -> None:
    found = [f for f in lint(body(sentence)) if f.rule == "content.unsourced-number"]
    assert len(found) == 1
    assert seen in found[0].message
    assert found[0].url == "draft.md:8"
    assert found[0].evidence == sentence


@pytest.mark.parametrize(
    "text",
    [
        "About 40% of teams skip it ([survey](https://example.com/survey)).",
        "About 40% of teams skip it, says https://example.com/survey today.",
        "About 40% of teams skip it.[^1]\n\n[^1]: https://example.com/s, checked 2026-12-01",
        "About 40% of teams skip it [1].",
        "About 40% of teams skip it. The [survey][s] covered 300 offices.\n\n[s]: https://example.com/s",
        "About 40% of teams skip it. Source: <https://example.com/survey>.",
        "3 in every 100 offices run out, per [the survey](https://example.com/s).",
        "[40% of teams](https://example.com/s) skip the checklist.",
    ],
)
def test_source_in_sentence_or_next_passes(text: str) -> None:
    assert "content.unsourced-number" not in rules(lint(body(text)))


def test_source_in_first_sentence_of_next_block_passes() -> None:
    text = "Teams save 40% with bulk orders.\n\nThat is from [a survey](https://example.com/s). More text."
    assert "content.unsourced-number" not in rules(lint(body(text)))


def test_source_two_sentences_later_does_not_count() -> None:
    text = "Teams save 40% with bulk orders. It adds up. See [the survey](https://example.com/s)."
    assert "content.unsourced-number" in rules(lint(body(text)))


def test_numbers_in_code_blocks_and_tables_are_ignored() -> None:
    text = "```\nprint('40% done, $5 left')\n```\n\n| Plan | Price |\n|---|---|\n| Basic | $9 |\n"
    found = rules(lint(body(text)))
    assert "content.unsourced-number" not in found
    assert "content.no-sources" not in found


def test_numbers_in_list_items_and_quotes_are_checked() -> None:
    text = "- Saves 25% on paper\n\n> Half of buyers pay 10% more."
    found = [f for f in lint(body(text)) if f.rule == "content.unsourced-number"]
    assert [f.url for f in found] == ["draft.md:8", "draft.md:10"]


def test_line_number_points_at_the_sentence_inside_a_paragraph() -> None:
    text = "First line here.\nSecond line costs $5 more."
    found = [f for f in lint(body(text)) if f.rule == "content.unsourced-number"]
    assert found[0].url == "draft.md:9"


# ---------------------------------------------------------------------------- sources section


def test_numbers_without_sources_section() -> None:
    found = [f for f in lint(body("Teams save 40% a year.")) if f.rule == "content.no-sources"]
    assert len(found) == 1
    assert found[0].message.startswith("The draft cites numbers")


def test_sources_section_lines_need_checked_dates_and_stale_ones_are_flagged() -> None:
    text = (
        "Teams save 40% ([survey](https://example.com/s)).\n\n## Sources\n\n"
        "- [Survey](https://example.com/s), checked 2026-11-30\n"
        "- [Report](https://example.com/r) (checked: 2026-01-02)\n"
        "- [Catalogue](https://example.com/c)\n"
        "- Notes kept by the team\n\n"
        "## Next steps\n\n- [Unrelated link](https://example.com/n)\n"
    )
    found = lint(body(text))
    undated = [f for f in found if f.rule == "content.no-sources"]
    stale = [f for f in found if f.rule == "content.stale-source"]
    assert [f.evidence for f in undated] == ["[Catalogue](https://example.com/c)"]
    assert len(stale) == 1 and "2026-01-02" in stale[0].message and "336 days" in stale[0].message
    assert stale[0].severity == "info"


def test_stale_limit_is_configurable() -> None:
    text = "## References\n\n- [Survey](https://example.com/s), checked 2026-11-01\n"
    assert "content.stale-source" in rules(lint(body(text)))
    cfg = ContentConfig(stale_after_days=60)
    assert "content.stale-source" not in rules(lint(body(text), config=cfg))


def test_footnotes_count_as_sources() -> None:
    text = "Teams save 40%.[^a]\n\n[^a]: Example survey, https://example.com/s"
    found = lint(body(text))
    assert [f.rule for f in found if f.rule == "content.no-sources"] == ["content.no-sources"]
    assert "checked" in next(f for f in found if f.rule == "content.no-sources").message


# ---------------------------------------------------------------------------- answer first


def test_answer_first_passes_for_short_opening() -> None:
    assert "content.answer-first" not in rules(lint(body("")))


def test_answer_first_skips_byline_and_image() -> None:
    text = (
        "# How long does setup take?\n\nPublished 2026-11-02 by Sam\n\n![Diagram](d.png)\n\n"
        "Setup takes about an hour. Most of it is waiting for the first sync.\n"
    )
    assert rules(lint(text)) == []


def test_answer_first_missing_when_heading_follows_title() -> None:
    found = [
        f for f in lint(DATED + "# Title\n\n## First section\n\nText.\n") if f.rule == "content.answer-first"
    ]
    assert found and found[0].message == "No answer paragraph right after the title"
    assert found[0].url == "draft.md:4"


def test_answer_first_too_long() -> None:
    long = " ".join(["word"] * 70) + "."
    found = [f for f in lint(DATED + f"# Title\n\n{long}\n") if f.rule == "content.answer-first"]
    assert found and "70 words" in found[0].message


def test_answer_first_only_counts_first_three_sentences() -> None:
    para = "One two three. Four five six. Seven eight nine. More " + " ".join(["words"] * 80) + "."
    cfg = ContentConfig(max_paragraph_sentences=10)
    assert "content.answer-first" not in rules(lint(DATED + f"# Title\n\n{para}\n", config=cfg))


def test_answer_first_limit_is_configurable() -> None:
    cfg = ContentConfig(answer_first_words=5)
    found = rules(lint(body(""), config=cfg))
    assert "content.answer-first" in found


def test_answer_first_with_front_matter_title_and_no_h1() -> None:
    text = "---\ntitle: How it works\ndate: 2026-11-01\n---\n\nIt works in three steps.\n"
    assert rules(lint(text)) == []


def test_answer_first_with_no_content() -> None:
    assert "content.answer-first" in rules(lint(DATED))


# ---------------------------------------------------------------------------- other rules


def test_banned_phrases_are_found_once_with_inflections() -> None:
    text = "This unlocks growth. It works seamlessly.\n\nWe delved deep, delving further. A game changer."
    found = [f for f in lint(body(text)) if f.rule == "content.banned-phrase"]
    assert [f.message for f in found] == [
        "Avoid 'unlock'",
        "Avoid 'seamless'",
        "Avoid 'delve'",
        "Avoid 'delve'",
        "Avoid 'game-changer'",
    ]


def test_banned_phrase_curly_apostrophe_and_not_inside_words_or_code() -> None:
    text = "In today’s fast-paced market. The unlockable door. Run `unlock --all`."
    found = [f.message for f in lint(body(text)) if f.rule == "content.banned-phrase"]
    assert found == ['Avoid "in today\'s fast-paced"']


def test_banned_phrases_configurable() -> None:
    cfg = ContentConfig(banned_phrases=["synergy"])
    found = [
        f.message for f in lint(body("Great synergy. Seamless."), config=cfg) if f.rule.endswith("phrase")
    ]
    assert found == ["Avoid 'synergy'"]


def test_long_paragraph() -> None:
    para = " ".join(f"Sentence {n} is here." for n in range(7))
    found = [f for f in lint(body(para)) if f.rule == "content.long-paragraph"]
    assert found and "7 sentences" in found[0].message


def test_missing_dates_and_ways_to_satisfy_it() -> None:
    plain = "# Title\n\nAnswer here.\n"
    assert "content.missing-dates" in rules(lint(plain))
    assert "content.missing-dates" not in rules(lint("Updated: 2 December 2026\n\n" + plain))
    assert "content.missing-dates" not in rules(lint(plain + "\nLast updated December 2, 2026.\n"))
    assert "content.missing-dates" not in rules(lint("+++\nlastmod = 2026-12-01\n+++\n" + plain))


def test_heading_case() -> None:
    text = (
        "## Why It Takes Longer Than You Think\n\nText.\n\n"
        "## Use Google Search Console daily\n\nText.\n\n"
        "## Getting Started\n\nText.\n\n"
        "## How Example Co Ships With Python\n\nText.\n\n"
        "## Install on macOS and Linux\n\nText.\n"
    )
    found = [
        f.evidence for f in lint(body(text), known_names=["Example Co"]) if f.rule == "content.heading-case"
    ]
    assert found == ["Why It Takes Longer Than You Think"]


def test_setext_headings_and_hr() -> None:
    draft = parse_markdown("Title\n=====\n\nAnswer.\n\nPart two\n--------\n\n---\n\nMore.\n")
    assert [(b.kind, b.level, b.text) for b in draft.blocks] == [
        ("heading", 1, "Title"),
        ("paragraph", 0, "Answer."),
        ("heading", 2, "Part two"),
        ("paragraph", 0, "More."),
    ]


def test_markdown_comments_link_definitions_and_lazy_quotes() -> None:
    draft = parse_markdown("<!-- hidden\n40% -->\n\n> quoted line\n> more\n\n[ref]: https://example.com/x\n")
    assert [(b.kind, b.text) for b in draft.blocks] == [("quote", "quoted line\nmore")]


# ---------------------------------------------------------------------------- HTML drafts

HTML = """<!doctype html>
<html lang="en"><head><title>Ignored title</title>
<meta property="article:published_time" content="2026-11-02">
<script type="application/ld+json">{"@type": "Article"}</script>
<style>p { color: red }</style>
</head><body><article>
<h1>How often should you reorder paper?</h1>
<p>Every four to six weeks for most offices.</p>
<h2>Why It Takes Longer Than You Think</h2>
<p>About 40% of teams wait too long.
Bulk costs <code>$5</code> less.</p>
<p>Teams save 12% with bulk orders.<sup><a href="#fn1">1</a></sup></p>
<pre>print("90% done")</pre>
<ul><li>Unlock savings</li></ul>
<div>Loose text costs $3 more.</div>
</article></body></html>
"""


def test_html_draft() -> None:
    found = lint(HTML, name="post.html")
    by_rule = {f.rule: f for f in found}
    assert [f.url for f in found if f.rule == "content.unsourced-number"] == ["post.html:10", "post.html:15"]
    assert by_rule["content.no-sources"].url == "post.html:10"
    assert by_rule["content.heading-case"].url == "post.html:9"
    assert by_rule["content.banned-phrase"].url == "post.html:14"
    assert "content.missing-dates" not in by_rule
    assert "content.answer-first" not in by_rule


def test_html_dates_from_time_and_json_ld_and_title_fallback() -> None:
    page = '<p>Intro text here.</p><p><time datetime="2026-11-02">2 Nov</time></p>'
    assert parse_html(page).has_dates
    ld = '<script type="application/ld+json">{"datePublished": "2026-11-02"}</script><p>Hi.</p>'
    assert parse_html(ld).has_dates
    titled = parse_html("<html><head><title>Page title</title></head><body><p>Text.</p></body></html>")
    assert titled.front["title"] == "Page title"
    nested = parse_html("<svg><svg><text>40%</text></svg></svg><p>After.<br>Line</p>")
    assert [(b.kind, b.text) for b in nested.blocks] == [("paragraph", "After.\nLine")]


def test_parse_draft_detects_html() -> None:
    assert parse_draft("<p>Hello</p>").blocks[0].kind == "paragraph"
    assert parse_draft("<p>Hello</p>", html=False).blocks[0].kind == "paragraph"
    assert parse_draft("Hello", name="x.htm").blocks[0].text == "Hello"


# ---------------------------------------------------------------------------- helpers and files


def test_split_sentences_keeps_decimals_abbreviations_and_domains() -> None:
    text = 'Use v3.11 on example.com, e.g. for tests. Dr. Rao agreed! Then stop? yes. "Quoted." End'
    spans = [text[s:e] for s, e in split_sentences(text)]
    assert spans == [
        "Use v3.11 on example.com, e.g. for tests.",
        "Dr. Rao agreed!",
        "Then stop? yes.",
        '"Quoted."',
        "End",
    ]


def test_rules_table_is_complete() -> None:
    for rule, (severity, source, checked) in RULES.items():
        assert rule.startswith("content.")
        assert severity in {"error", "warning", "info"}
        assert source.startswith("https://") and checked == "2026-12-04"


def test_example_drafts() -> None:
    clean = lint_file(EXAMPLES / "clean.md", today=TODAY, known_names=["Example Co"])
    assert clean == []
    messy = rules(lint_file(EXAMPLES / "needs-work.md", today=TODAY))
    for rule in RULES:
        assert rule in messy, rule


def test_lint_paths_reports_unreadable_files(tmp_path: Path) -> None:
    good = tmp_path / "a.md"
    good.write_text("# T\n\nAnswer.\n", encoding="utf-8")
    report = lint_paths([good, tmp_path / "missing.md"], today=TODAY)
    assert report.checks == ["content"]
    assert any("missing.md" in u for u in report.unverified)
    assert rules(report.findings) == ["content.missing-dates"]
    assert lint_paths([]).target == "drafts"
