"""The research cadence: what to look at today, and one Markdown log of what was done.

The log is a single file (``DONE.md`` by default) with one dated section per day, newest first::

    ## 2026-12-04

    - [x] Re-read the crawler registry — owner: Sam — source: <https://example.com/bots> — checked 2026-12-04
    - [ ] Refresh the pricing page answers — owner: Asha

Anything else in the file (a title, notes under a day) is kept as written. Answerable never creates a file
per day.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from ._rules import CHECKED, METHOD_URL, RuleTable, make_finding
from .findings import Finding

if TYPE_CHECKING:
    from .config import CadenceConfig


RULES: RuleTable = {
    "log.stale-fact": ("info", METHOD_URL, CHECKED),
    "log.open-task": ("info", METHOD_URL, CHECKED),
    "log.order": ("warning", METHOD_URL, CHECKED),
    "log.duplicate-day": ("warning", METHOD_URL, CHECKED),
}

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass
class DayFocus:
    """The focus for one weekday and the checks that go with it."""

    focus: str
    checks: list[str] = field(default_factory=list)


def _defaults() -> dict[str, DayFocus]:
    return {
        "mon": DayFocus(
            "Technical health and Search Console",
            [
                "Baseline: home page, /robots.txt, /sitemap.xml, /llms.txt and three rotating pages",
                "Search Console: striking-distance queries (positions 8-20), crawl errors, indexing",
                "Run answerable audit on the main site and fix new errors",
            ],
        ),
        "tue": DayFocus(
            "Content gaps",
            [
                "List questions people ask that no page answers well",
                "Refresh the weakest answer, answer-first; run answerable lint until it is clean",
            ],
        ),
        "wed": DayFocus(
            "Competitors",
            [
                "Check competitor sitemaps for new pages",
                "Note schema, pricing and positioning changes, with links and dates",
            ],
        ),
        "thu": DayFocus(
            "Entity and listings",
            [
                "Check the one entity sentence matches on the site, schema, llms.txt and profiles",
                "Check the profiles and directories that engines cite",
            ],
        ),
        "fri": DayFocus(
            "GEO",
            [
                "Check AI-crawler access with answerable bots",
                "Ask two questions from the AI-answer matrix; record them with answerable matrix record",
            ],
        ),
        "sat": DayFocus(
            "Linkable assets and original data",
            [
                "Improve one tool, dataset or template others can cite",
                "Check every source on it carries a checked date",
            ],
        ),
        "sun": DayFocus(
            "Refresh and internal links",
            [
                "Update the oldest important page for real (not just its date)",
                "Add internal links: hub, pillar, siblings and one product or contact page",
                "Write the week's measurement notes in the log",
            ],
        ),
    }


DEFAULT_WEEKDAYS: dict[str, DayFocus] = _defaults()
DEFAULT_MONTHLY: tuple[str, ...] = (
    "Run the full AI-answer matrix (every question, every engine you can reach)",
    "Competitor watch: three competitors, what changed and what you change in response",
    "AI-landscape scan: what engines and webmaster tools changed this month, from their own docs",
    "Re-check the AI-crawler registry against vendor pages (answerable bots --list shows the sources)",
    "Note the month's numbers from Search Console, Bing Webmaster Tools and analytics",
)
DEFAULT_QUARTERLY: tuple[str, ...] = (
    "Full crawl: answerable audit --max-pages 500",
    "Refresh the keyword and question list by intent",
    "Update the seasonal calendar for the next quarter",
    "Review the method itself",
)


@dataclass
class Plan:
    """One day's checklist."""

    day: date
    weekday: str
    focus: str
    checks: list[str]
    monthly: list[str] = field(default_factory=list)
    quarterly: list[str] = field(default_factory=list)

    @property
    def all_checks(self) -> list[str]:
        return [*self.checks, *self.monthly, *self.quarterly]

    def to_markdown(self) -> str:
        lines = [f"# {self.day.isoformat()} ({self.weekday}): {self.focus}", ""]
        lines += [f"- [ ] {c}" for c in self.checks]
        if self.monthly:
            lines += ["", "## First run this month", ""] + [f"- [ ] {c}" for c in self.monthly]
        if self.quarterly:
            lines += ["", "## First run this quarter", ""] + [f"- [ ] {c}" for c in self.quarterly]
        return "\n".join(lines) + "\n"


@dataclass
class Task:
    """One line in the log. ``day`` and ``line`` are filled in when a log is parsed."""

    text: str
    owner: str = ""
    done: bool = False
    source: str | None = None
    checked: str | None = None
    day: date | None = None
    line: int = 0

    def render(self) -> str:
        parts = [f"- [{'x' if self.done else ' '}] {_clean(self.text)}"]
        if self.owner:
            parts.append(f"owner: {_clean(self.owner)}")
        if self.source:
            parts.append(f"source: <{self.source.strip()}>")
        if self.checked:
            parts.append(f"checked {self.checked}")
        return SEP.join(parts)

    def same_as(self, other: Task) -> bool:
        return _norm(self.text) == _norm(other.text) and _norm(self.owner) == _norm(other.owner)


SEP = " — "
_DAY_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*$")
_TASK_RE = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.*?)\s*$")
_CHECKED_RE = re.compile(r"\bchecked:?\s+(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s<>]+")
HEADER = "# Done log\n\nNewest day first. One section per day; tasks are `- [ ]` open or `- [x]` done.\n"


def plan_for(
    day: date,
    config: CadenceConfig | None = None,
    *,
    log_path: str | Path | None = None,
    tasks: Sequence[Task] | None = None,
) -> Plan:
    """The checklist for ``day``.

    Monthly (and quarterly) extras are added when the log has no section from an earlier day in the same
    month (quarter): that is, when this is the first run of the period. Pass ``tasks`` (already parsed) or
    ``log_path``; with neither, the day counts as a first run.
    """
    from .config import CadenceConfig

    cfg = config or CadenceConfig()
    if tasks is None:
        tasks = log_tasks(log_path) if log_path is not None and Path(log_path).is_file() else []
    days = set(log_days(log_path)) if log_path is not None and Path(log_path).is_file() else set()
    days.update(t.day for t in tasks if t.day is not None)
    earlier = [d for d in days if d < day]
    first_month = not any(d.year == day.year and d.month == day.month for d in earlier)
    first_quarter = not any(d.year == day.year and _quarter(d) == _quarter(day) for d in earlier)
    key = WEEKDAY_KEYS[day.weekday()]
    focus = cfg.weekdays.get(key) or DEFAULT_WEEKDAYS[key]
    return Plan(
        day=day,
        weekday=day.strftime("%A"),
        focus=focus.focus,
        checks=list(focus.checks),
        monthly=list(cfg.monthly) if first_month else [],
        quarterly=list(cfg.quarterly) if first_quarter else [],
    )


def _quarter(d: date) -> int:
    return (d.month - 1) // 3


# ---------------------------------------------------------------------------- log file


@dataclass
class _Section:
    day: date
    start: int  # index of the "## date" line
    end: int  # index one past the last line of the section


def _sections(lines: list[str]) -> list[_Section]:
    heads: list[tuple[int, date]] = []
    for i, line in enumerate(lines):
        m = _DAY_RE.match(line)
        if m:
            try:
                heads.append((i, date.fromisoformat(m.group(1))))
            except ValueError:
                continue
    out: list[_Section] = []
    for n, (i, d) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        # a level-1/2 heading that is not a date also ends the section
        for j in range(i + 1, end):
            if re.match(r"^#{1,2}\s", lines[j]):
                end = j
                break
        out.append(_Section(d, i, end))
    return out


def log_days(path: str | Path) -> list[date]:
    """Dated sections in file order."""
    return [s.day for s in _sections(Path(path).read_text(encoding="utf-8").splitlines())]


def log_add(path: str | Path, day: date, tasks: Iterable[Task]) -> list[Task]:
    """Add ``tasks`` under ``day``'s section, creating the file or the section as needed.

    Sections stay newest first. Adding a task that is already in that day's section (same text and owner)
    does not duplicate it; adding it as done marks the existing line done. Returns the tasks actually
    written or changed.
    """
    p = Path(path)
    text = p.read_text(encoding="utf-8") if p.is_file() else HEADER
    lines = text.splitlines()
    sections = _sections(lines)
    section = next((s for s in sections if s.day == day), None)
    changed: list[Task] = []

    if section is None:
        insert_at = next((s.start for s in sections if s.day < day), None)
        if insert_at is None:
            insert_at = len(lines)
            while insert_at > 0 and not lines[insert_at - 1].strip():
                insert_at -= 1
        new_tasks = _unique(tasks)
        block = [f"## {day.isoformat()}", "", *(t.render() for t in new_tasks), ""]
        before = lines[:insert_at]
        if before and before[-1].strip():
            before.append("")
        lines = before + block + lines[insert_at:]
        changed = new_tasks
    else:
        existing = _parse_tasks(lines, section)
        last_task = max((t.line - 1 for t in existing), default=None)
        additions: list[str] = []
        for task in _unique(tasks):
            match = next((e for e in existing if e.same_as(task)), None)
            if match is None:
                additions.append(task.render())
                changed.append(task)
            elif task.done and not match.done:
                idx = match.line - 1
                lines[idx] = re.sub(r"\[ \]", "[x]", lines[idx], count=1)
                match.done = True
                changed.append(match)
        if additions:
            if last_task is not None:
                at = last_task + 1
            else:
                at = section.end
                while at > section.start + 1 and not lines[at - 1].strip():
                    at -= 1
                additions = ["", *additions]
            if at < len(lines) and lines[at].strip() and not _TASK_RE.match(lines[at]):
                additions.append("")
            lines[at:at] = additions

    out = "\n".join(lines).rstrip("\n") + "\n"
    if out != text:
        p.write_text(out, encoding="utf-8")
    return changed


def _unique(tasks: Iterable[Task]) -> list[Task]:
    out: list[Task] = []
    for t in tasks:
        if not t.text.strip():
            raise ValueError("a task needs some text")
        if not any(o.same_as(t) for o in out):
            out.append(t)
    return out


def log_tasks(path: str | Path) -> list[Task]:
    """Parse every task line in the log, newest section first (file order)."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    out: list[Task] = []
    for section in _sections(lines):
        out.extend(_parse_tasks(lines, section))
    return out


def _parse_tasks(lines: list[str], section: _Section) -> list[Task]:
    out: list[Task] = []
    for i in range(section.start + 1, section.end):
        m = _TASK_RE.match(lines[i])
        if not m:
            continue
        task = parse_task_line(m.group(2), done=m.group(1).lower() == "x")
        task.day = section.day
        task.line = i + 1
        out.append(task)
    return out


def parse_task_line(body: str, *, done: bool = False) -> Task:
    """Split ``text — owner: X — source: <url> — checked YYYY-MM-DD`` from the right."""
    parts = body.split(SEP)
    owner = ""
    source: str | None = None
    checked: str | None = None
    while len(parts) > 1:
        piece = parts[-1].strip()
        low = piece.lower()
        if low.startswith("owner:") and not owner:
            owner = piece[6:].strip()
        elif low.startswith("source:") and source is None:
            source = piece[7:].strip().strip("<>").strip()
        elif re.fullmatch(r"checked:?\s+\d{4}-\d{2}-\d{2}", piece, re.IGNORECASE) and checked is None:
            checked = piece.split()[-1]
        else:
            break
        parts.pop()
    text = SEP.join(parts).strip()
    if checked is None:
        m = _CHECKED_RE.search(text)
        checked = m.group(1) if m else None
    return Task(text=text, owner=owner, done=done, source=source, checked=checked)


def log_check(
    path: str | Path, today: date, max_age_days: int = 30, *, open_days: int | None = None
) -> list[Finding]:
    """Flag stale facts and old open tasks in the log, plus sections out of order.

    A fact is any line in a dated section that says ``checked YYYY-MM-DD``; it is stale when that date is
    more than ``max_age_days`` before ``today`` and no newer line re-checks the same source (or text). An
    open task is flagged when its day is more than ``open_days`` (default ``max_age_days``) old and the same
    task was not done in a later section.
    """
    p = Path(path)
    name = p.name
    lines = p.read_text(encoding="utf-8").splitlines()
    sections = _sections(lines)
    out: list[Finding] = []
    limit_open = max_age_days if open_days is None else open_days

    seen_days: dict[date, int] = {}
    for prev, cur in zip(sections, sections[1:], strict=False):
        if cur.day > prev.day:
            out.append(
                _f(
                    "log.order",
                    f"{cur.day} comes after the older {prev.day}; keep the newest day first",
                    f"{name}:{cur.start + 1}",
                    lines[cur.start],
                    "Move this section above the older one.",
                )
            )
    for s in sections:
        if s.day in seen_days:
            out.append(
                _f(
                    "log.duplicate-day",
                    f"{s.day} has more than one section",
                    f"{name}:{s.start + 1}",
                    lines[s.start],
                    f"Merge it into the section at line {seen_days[s.day]}.",
                )
            )
        else:
            seen_days[s.day] = s.start + 1

    # facts: newest check per key wins
    latest: dict[str, tuple[date, int, str]] = {}
    for s in sections:
        for i in range(s.start + 1, s.end):
            m = _CHECKED_RE.search(lines[i])
            if not m:
                continue
            try:
                when = date.fromisoformat(m.group(1))
            except ValueError:
                continue
            tm = _TASK_RE.match(lines[i])
            body = tm.group(2) if tm else lines[i]
            task = parse_task_line(body)
            urls = _URL_RE.findall(lines[i])
            key = (task.source or (urls[0].rstrip(">)") if urls else "") or _norm(task.text)).lower()
            if key not in latest or when > latest[key][0]:
                latest[key] = (when, i + 1, lines[i].strip())
    for when, line_no, raw in sorted(latest.values(), key=lambda v: v[1]):
        age = (today - when).days
        if age > max_age_days:
            out.append(
                _f(
                    "log.stale-fact",
                    f"Last checked {when} ({age} days ago, limit {max_age_days})",
                    f"{name}:{line_no}",
                    raw,
                    "Re-read the source and log the new check with today's date.",
                )
            )

    all_tasks: list[Task] = []
    for s in sections:
        all_tasks.extend(_parse_tasks(lines, s))
    for t in all_tasks:
        if t.done or t.day is None:
            continue
        age = (today - t.day).days
        if age <= limit_open:
            continue
        closed = any(o.done and o.same_as(t) and o.day is not None and o.day >= t.day for o in all_tasks)
        if closed:
            continue
        who = f" (owner: {t.owner})" if t.owner else ""
        out.append(
            _f(
                "log.open-task",
                f"Open for {age} days{who}",
                f"{name}:{t.line}",
                t.text,
                "Do it, hand it to someone, or drop it from the log.",
            )
        )
    return out


def _f(rule: str, message: str, url: str, evidence: str, fix: str) -> Finding:
    return make_finding(RULES, rule, message, url=url, evidence=evidence, fix=fix)


def _clean(text: str) -> str:
    return " ".join(text.split())


def _norm(text: str) -> str:
    return " ".join(text.lower().split())
