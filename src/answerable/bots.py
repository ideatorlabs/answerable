"""The AI-crawler registry and what a site's robots.txt does to each crawler.

The registry (``data/bots.json``) comes from each vendor's own documentation and carries the date it was read.
The practical point most sites miss: vendors separate the crawler that feeds their *search* answers from the
one that collects *training* data. Blocking a search crawler takes the site out of that engine's answers;
blocking a training crawler does not.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any

from ._rules import CHECKED, METHOD_URL, RuleTable, make_finding
from .findings import Finding
from .robots import SPEC_URL, RobotsTxt

RULES: RuleTable = {
    "robots.ai-search-blocked": ("warning", METHOD_URL, CHECKED),  # finding source: the vendor's bot page
    "robots.training-blocked": ("info", METHOD_URL, CHECKED),  # finding source: the vendor's bot page
    "robots.all-blocked": ("error", SPEC_URL, CHECKED),
    "robots.unreachable": ("error", SPEC_URL, CHECKED),
    "robots.missing": ("info", SPEC_URL, CHECKED),
    "robots.bot-unverified": ("info", METHOD_URL, CHECKED),
}

SEARCH_PURPOSES = ("search", "user-fetch")


@dataclass(frozen=True)
class Bot:
    token: str
    vendor: str
    purpose: str  # training | search | user-fetch | ads | control | other
    robots: str  # obeys | unstated | may-ignore | control
    engine: str
    source: str
    ip_ranges: str | None = None
    unverified: str = ""


@dataclass(frozen=True)
class Registry:
    checked: str
    note: str
    bots: tuple[Bot, ...]

    def get(self, token: str) -> Bot | None:
        wanted = token.lower()
        return next((b for b in self.bots if b.token.lower() == wanted), None)


@lru_cache(maxsize=1)
def load_registry() -> Registry:
    """Load the packaged registry (``answerable/data/bots.json``)."""
    data: dict[str, Any] = json.loads(
        resources.files("answerable").joinpath("data/bots.json").read_text(encoding="utf-8")
    )
    bots = tuple(
        Bot(
            token=b["token"],
            vendor=b["vendor"],
            purpose=b["purpose"],
            robots=b["robots"],
            engine=b.get("engine") or "",
            source=b["source"],
            ip_ranges=b.get("ip_ranges"),
            unverified=b.get("unverified") or "",
        )
        for b in data["bots"]
    )
    return Registry(checked=data["checked"], note=data.get("note", ""), bots=bots)


@dataclass(frozen=True)
class AccessRow:
    bot: Bot
    path: str
    allowed: bool
    decided_by: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "token": self.bot.token,
            "vendor": self.bot.vendor,
            "purpose": self.bot.purpose,
            "robots": self.bot.robots,
            "engine": self.bot.engine,
            "path": self.path,
            "allowed": self.allowed,
            "decided_by": self.decided_by,
            "source": self.bot.source,
        }


def access_matrix(robots: RobotsTxt, path: str = "/", registry: Registry | None = None) -> list[AccessRow]:
    """One row per registry entry: may it fetch ``path``, and which line (or status) decided."""
    registry = registry or load_registry()
    rows = []
    for bot in registry.bots:
        decision = robots.decide(bot.token, path)
        rows.append(
            AccessRow(bot=bot, path=decision.path, allowed=decision.allowed, decided_by=decision.explain())
        )
    return rows


def check_bots(
    robots: RobotsTxt, *, url: str = "", path: str = "/", registry: Registry | None = None
) -> list[Finding]:
    """Findings about the robots.txt fetch itself and about each AI crawler's access to ``path``."""
    registry = registry or load_registry()
    url = url or robots.url
    findings: list[Finding] = []

    if robots.mode == "disallow-all":
        findings.append(
            make_finding(
                RULES,
                "robots.unreachable",
                "robots.txt could not be fetched; crawlers that follow RFC 9309 treat the whole site as "
                "disallowed.",
                url=url,
                evidence=robots.reason,
                fix="Make /robots.txt answer with 200 (or 404 if you have no rules); fix the server error.",
            )
        )
    elif robots.mode == "allow-all":
        findings.append(
            make_finding(
                RULES,
                "robots.missing",
                "No robots.txt rules apply; every crawler may fetch everything.",
                url=url,
                evidence=robots.reason,
                fix="Nothing to do unless you want to limit some crawlers; then publish /robots.txt.",
            )
        )
    else:
        star = robots.decide("*", "/")
        if not star.allowed and star.rule is not None:
            findings.append(
                make_finding(
                    RULES,
                    "robots.all-blocked",
                    "The * group disallows /, so every crawler without its own group is blocked.",
                    url=url,
                    evidence=star.explain(),
                    fix="Remove 'Disallow: /' from the * group, or add groups for the crawlers you want.",
                )
            )

    rows = access_matrix(robots, path, registry)
    by_vendor: dict[str, list[AccessRow]] = {}
    for row in rows:
        by_vendor.setdefault(row.bot.vendor, []).append(row)

    for row in rows:
        bot = row.bot
        if row.allowed or robots.mode == "disallow-all":
            continue  # an unreachable robots.txt is already one error; don't repeat it per crawler
        if bot.purpose in SEARCH_PURPOSES:
            engine = bot.engine or bot.vendor
            if bot.purpose == "search":
                effect = f"the site can drop out of {engine} answers."
            else:
                effect = f"{engine} cannot open these pages when a user asks it to."
            message = f"{bot.token} ({bot.vendor}, {bot.purpose}) is blocked from {row.path}; {effect}"
            if bot.robots == "may-ignore":
                message += " The vendor says robots.txt may not apply to user-initiated fetches."
            findings.append(
                make_finding(
                    RULES,
                    "robots.ai-search-blocked",
                    message,
                    url=url,
                    evidence=f"{bot.token}: {row.decided_by}",
                    source=bot.source,
                    checked=registry.checked,
                    fix=f"If you want to appear in {bot.engine or bot.vendor} answers, allow {bot.token}.",
                )
            )
        elif bot.purpose == "training" or bot.robots == "control":
            search_rows = [r for r in by_vendor[bot.vendor] if r.bot.purpose == "search"]
            message = f"{bot.token} ({bot.vendor}, training) is blocked from {row.path}: pages stay out of "
            message += f"{bot.vendor} model training."
            if search_rows:
                states = ", ".join(
                    f"{r.bot.token} {'allowed' if r.allowed else 'blocked'}" for r in search_rows
                )
                message += f" This does not remove the site from {bot.vendor} search answers ({states})."
            findings.append(
                make_finding(
                    RULES,
                    "robots.training-blocked",
                    message,
                    url=url,
                    evidence=f"{bot.token}: {row.decided_by}",
                    source=bot.source,
                    checked=registry.checked,
                    fix="This is the site owner's choice; no change needed if it is intended.",
                )
            )

    for bot in registry.bots:
        if bot.unverified:
            findings.append(
                make_finding(
                    RULES,
                    "robots.bot-unverified",
                    f"The registry entry for {bot.token} could not be confirmed on the vendor's page.",
                    url=url,
                    evidence=bot.unverified,
                    source=bot.source,
                    checked=registry.checked,
                    fix="Check the vendor page by hand before relying on this row.",
                )
            )
    return findings
