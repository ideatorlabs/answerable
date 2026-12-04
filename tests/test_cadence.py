from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from answerable.cadence import (
    DEFAULT_MONTHLY,
    DEFAULT_QUARTERLY,
    HEADER,
    DayFocus,
    Task,
    log_add,
    log_check,
    log_days,
    log_tasks,
    parse_task_line,
    plan_for,
)
from answerable.config import CadenceConfig

FRI = date(2026, 12, 4)


def test_plan_follows_the_weekday_defaults() -> None:
    focuses = [plan_for(date(2026, 11, 30 + n) if n < 1 else date(2026, 12, n)).focus for n in range(7)]
    assert focuses == [
        "Technical health and Search Console",
        "Content gaps",
        "Competitors",
        "Entity and listings",
        "GEO",
        "Linkable assets and original data",
        "Refresh and internal links",
    ]
    plan = plan_for(FRI)
    assert plan.weekday == "Friday" and plan.checks


def test_monthly_and_quarterly_extras_on_first_run(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    first = plan_for(FRI, log_path=log)  # no log yet: first run of month and quarter
    assert first.monthly == list(DEFAULT_MONTHLY) and first.quarterly == list(DEFAULT_QUARTERLY)

    log_add(log, date(2026, 11, 20), [Task("Earlier work", "Sam")])
    plan = plan_for(FRI, log_path=log)  # earlier day in the quarter, not this month
    assert plan.monthly and not plan.quarterly

    log_add(log, date(2026, 12, 1), [Task("Monthly matrix", "Sam", done=True)])
    plan = plan_for(FRI, log_path=log)
    assert plan.monthly == [] and plan.quarterly == []

    # today's own section does not count as an earlier run
    same_day = plan_for(date(2026, 12, 1), log_path=log)
    assert same_day.monthly and not same_day.quarterly
    assert plan_for(FRI, tasks=[Task("x", day=date(2026, 12, 2))]).monthly == []


def test_plan_markdown_and_custom_config() -> None:
    cfg = CadenceConfig(
        weekdays={"fri": DayFocus("Matrix day", ["Ask the questions"])},
        monthly=["Monthly thing"],
        quarterly=["Quarterly thing"],
    )
    plan = plan_for(FRI, cfg)
    assert plan.all_checks == ["Ask the questions", "Monthly thing", "Quarterly thing"]
    md = plan.to_markdown()
    assert md.startswith("# 2026-12-04 (Friday): Matrix day\n")
    assert "## First run this month\n\n- [ ] Monthly thing" in md
    assert "## First run this quarter\n\n- [ ] Quarterly thing" in md
    assert plan_for(date(2026, 12, 7), cfg).focus == "Technical health and Search Console"


# ---------------------------------------------------------------------------- the log file


def test_log_round_trip_newest_first_and_idempotent(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    before = set(tmp_path.iterdir())
    log_add(log, date(2026, 12, 2), [Task("Audit the site", "Asha")])
    log_add(
        log,
        date(2026, 12, 4),
        [Task("Re-read the crawler list", "Sam", True, "https://example.com/bots", checked="2026-12-04")],
    )
    log_add(log, date(2026, 12, 3), [Task("Lint drafts", "Ravi")])  # back-dated: goes in the middle
    log_add(log, date(2026, 11, 1), [Task("Old task", "Sam")])  # oldest: goes last
    assert set(tmp_path.iterdir()) == before | {log}  # one file, nothing else

    text = log.read_text(encoding="utf-8")
    assert text.startswith(HEADER)
    assert log_days(log) == [date(2026, 12, 4), date(2026, 12, 3), date(2026, 12, 2), date(2026, 11, 1)]

    # re-adding the same tasks changes nothing
    assert log_add(log, date(2026, 12, 3), [Task("Lint  drafts", "ravi")]) == []
    assert log.read_text(encoding="utf-8") == text

    tasks = log_tasks(log)
    assert [(t.text, t.owner, t.done, t.day) for t in tasks] == [
        ("Re-read the crawler list", "Sam", True, date(2026, 12, 4)),
        ("Lint drafts", "Ravi", False, date(2026, 12, 3)),
        ("Audit the site", "Asha", False, date(2026, 12, 2)),
        ("Old task", "Sam", False, date(2026, 11, 1)),
    ]
    assert tasks[0].source == "https://example.com/bots" and tasks[0].checked == "2026-12-04"
    assert [(f.rule, f.evidence) for f in log_check(log, FRI)] == [("log.open-task", "Old task")]


def test_log_extends_a_day_and_marks_done(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    log_add(log, FRI, [Task("First", "Sam")])
    changed = log_add(
        log, FRI, [Task("Second", "Sam"), Task("First", "Sam", done=True), Task("Second", "Sam")]
    )
    assert [t.text for t in changed] == ["Second", "First"]
    tasks = log_tasks(log)
    assert [(t.text, t.done) for t in tasks] == [("First", True), ("Second", False)]
    assert log.read_text(encoding="utf-8").count("## 2026-12-04") == 1


def test_log_keeps_notes_and_adds_below_a_section_without_tasks(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    log.write_text(
        "# Team log\n\nNotes up top.\n\n## 2026-12-04\n\nA free-text note.\n\n"
        "## 2026-12-01\n\n- [x] Done thing\n",
        encoding="utf-8",
    )
    log_add(log, FRI, [Task("New", "Asha")])
    assert log.read_text(encoding="utf-8") == (
        "# Team log\n\nNotes up top.\n\n## 2026-12-04\n\nA free-text note.\n\n- [ ] New — owner: Asha\n\n"
        "## 2026-12-01\n\n- [x] Done thing\n"
    )
    log_add(log, date(2026, 12, 1), [Task("Another", "")])
    assert "- [x] Done thing\n- [ ] Another\n" in log.read_text(encoding="utf-8")


def test_log_add_into_an_empty_trailing_section(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    log.write_text("## 2026-12-04\n", encoding="utf-8")
    log_add(log, FRI, [Task("Only", "Sam")])
    assert log.read_text(encoding="utf-8") == "## 2026-12-04\n\n- [ ] Only — owner: Sam\n"
    with pytest.raises(ValueError, match="needs some text"):
        log_add(log, FRI, [Task("  ")])


def test_parse_task_line_from_the_right() -> None:
    t = parse_task_line(
        "Compare A — B pages — owner: Sam — source: <https://example.com/x> — checked 2026-11-30"
    )
    assert (t.text, t.owner, t.source, t.checked) == (
        "Compare A — B pages",
        "Sam",
        "https://example.com/x",
        "2026-11-30",
    )
    plain = parse_task_line("Price page checked 2026-10-01 against the catalogue")
    assert plain.checked == "2026-10-01" and plain.owner == ""
    assert Task("Text", "Sam", source="https://example.com/", checked="2026-12-01").render() == (
        "- [ ] Text — owner: Sam — source: <https://example.com/> — checked 2026-12-01"
    )


def test_log_check_flags_stale_facts_and_old_open_tasks(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    log.write_text(
        "# Log\n\n"
        "## 2026-12-03\n\n"
        "- [x] Pricing source — owner: Sam — source: <https://example.com/prices> — checked 2026-12-03\n"
        "- [x] Fix titles — owner: Asha\n\n"
        "## 2026-10-01\n\n"
        "- [x] Pricing source — owner: Sam — source: <https://example.com/prices> — checked 2026-10-01\n"
        "- [x] Crawler list — owner: Ravi — source: <https://example.com/bots> — checked 2026-10-01\n"
        "- [ ] Fix titles — owner: Asha\n"
        "- [ ] Write the data page — owner: Ravi\n"
        "Survey numbers checked 2026-09-01 at https://example.com/survey\n"
        "Bad date checked 2026-13-45\n",
        encoding="utf-8",
    )
    found = log_check(log, FRI)
    stale = [f for f in found if f.rule == "log.stale-fact"]
    open_ = [f for f in found if f.rule == "log.open-task"]
    assert [f.url for f in stale] == ["DONE.md:11", "DONE.md:14"]
    assert "64 days ago" in stale[0].message
    assert [f.evidence for f in open_] == ["Write the data page"]
    assert open_[0].message == "Open for 64 days (owner: Ravi)" and open_[0].url == "DONE.md:13"
    assert log_check(log, FRI, 100) == []
    assert [f.rule for f in log_check(log, FRI, 100, open_days=10)] == ["log.open-task"]


def test_log_check_flags_order_and_duplicate_days(tmp_path: Path) -> None:
    log = tmp_path / "DONE.md"
    log.write_text(
        "## 2026-12-01\n\n- [x] A\n\n## 2026-12-04\n\n- [x] B\n\n## 2026-12-01\n\n## 2026-99-01\n\n# Other\n",
        encoding="utf-8",
    )
    found = log_check(log, FRI)
    assert [(f.rule, f.url) for f in found] == [
        ("log.order", "DONE.md:5"),
        ("log.duplicate-day", "DONE.md:9"),
    ]
    assert "line 1" in found[1].fix
