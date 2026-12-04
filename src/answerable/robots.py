"""A robots.txt parser that follows RFC 9309 exactly.

Python's ``urllib.robotparser`` applies the first matching rule; RFC 9309 says the most specific rule (the
one with the most octets) wins and that ``allow`` wins a tie. Crawlers that follow the RFC therefore read some
files differently from ``robotparser``, so Answerable carries its own parser.

What this module implements (https://www.rfc-editor.org/rfc/rfc9309.html):

- groups: one or more ``user-agent`` lines followed by rules; a ``user-agent`` line after a rule starts a new
  group; other records such as ``Sitemap`` do not end a group; rules before the first group are ignored;
- product tokens are matched case-insensitively; every group naming the token is merged; otherwise the ``*``
  groups apply; with neither, everything is allowed;
- paths match from the first octet, case-sensitively; ``*`` matches any sequence and a trailing ``$`` anchors
  the end; the longest matching pattern decides and ``allow`` wins a tie; ``/robots.txt`` is always allowed;
- percent-encoding is normalised on both sides before comparison (non-ASCII as UTF-8, unreserved escapes
  decoded);
- fetch results: 2xx is parsed, 4xx means everything is allowed, 5xx or unreachable means everything is
  disallowed; at most 500 KiB is parsed.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from .http import Fetched

SPEC_URL = "https://www.rfc-editor.org/rfc/rfc9309.html"
MAX_BYTES = 500 * 1024  # RFC 9309 section 2.5: the parsing limit must be at least 500 KiB

Mode = Literal["rules", "allow-all", "disallow-all"]

_LINES = re.compile(r"\r\n|\r|\n")
_TOKEN = re.compile(r"[A-Za-z_-]+")
_HEX = frozenset("0123456789abcdefABCDEF")
_UNRESERVED = frozenset(string.ascii_letters + string.digits + "-._~")


def normalize(value: str, *, pattern: bool = False) -> str:
    """Bring a path (or a rule pattern) into the form RFC 9309 compares.

    Non-ASCII characters, spaces and controls are percent-encoded as UTF-8; escapes of unreserved characters
    (letters, digits, ``-._~``) are decoded; other escapes get upper-case hex. In a path, a literal ``*`` or
    ``$`` is encoded (``%2A``, ``%24``) so that a rule can match it verbatim; in a pattern, ``*`` stays a
    wildcard and only a final ``$`` stays an anchor.
    """
    out: list[str] = []
    i, n = 0, len(value)
    while i < n:
        ch = value[i]
        if ch == "%" and i + 2 < n and value[i + 1] in _HEX and value[i + 2] in _HEX:
            hex_pair = value[i + 1 : i + 3].upper()
            decoded = chr(int(hex_pair, 16))
            out.append(decoded if decoded in _UNRESERVED else "%" + hex_pair)
            i += 3
            continue
        if ord(ch) > 0x7E or ord(ch) <= 0x20:
            out.append("".join(f"%{b:02X}" for b in ch.encode("utf-8", "surrogatepass")))
        elif ch == "*" and not pattern:
            out.append("%2A")
        elif ch == "$" and not (pattern and i == n - 1):
            out.append("%24")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def product_token(value: str) -> str:
    """The product token a ``user-agent`` value names, lower-cased (``Googlebot/2.1`` -> ``googlebot``)."""
    value = value.strip()
    if value.startswith("*"):
        return "*"
    match = _TOKEN.match(value)
    return match.group(0).lower() if match else value.lower()


def path_of(path_or_url: str) -> str:
    """The part of a URL robots.txt rules match: path plus query, never the fragment."""
    value = path_or_url.strip()
    if value.lower().startswith(("http://", "https://", "//")):
        parts = urlsplit(value)
        path = parts.path or "/"
        return path + (f"?{parts.query}" if parts.query else "")
    value = value.split("#", 1)[0]
    if not value.startswith("/"):
        value = "/" + value
    return value


@dataclass(frozen=True)
class Rule:
    """One ``allow`` or ``disallow`` line. ``pattern`` is normalised; ``text`` is the line as written."""

    allow: bool
    pattern: str
    line: int
    text: str

    @property
    def length(self) -> int:
        """Specificity: the number of octets in the pattern."""
        return len(self.pattern.encode("utf-8"))

    def matches(self, normalized_path: str) -> bool:
        return _compile(self.pattern).match(normalized_path) is not None


_COMPILED: dict[str, re.Pattern[str]] = {}


def _compile(pattern: str) -> re.Pattern[str]:
    cached = _COMPILED.get(pattern)
    if cached is not None:
        return cached
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    body = re.sub(r"\*+", "*", body)
    regex = ".*".join(re.escape(part) for part in body.split("*")) + (r"\Z" if anchored else "")
    compiled = re.compile(regex, re.DOTALL)
    if len(_COMPILED) < 4096:
        _COMPILED[pattern] = compiled
    return compiled


@dataclass
class Group:
    """A group: the ``user-agent`` values as written and the rules that follow them, in file order."""

    agents: list[str]
    rules: list[Rule] = field(default_factory=list)
    line: int = 0
    fallback: bool = False  # True when this is the ``*`` group applied because no group named the token

    @property
    def tokens(self) -> list[str]:
        return [product_token(a) for a in self.agents]

    def label(self) -> str:
        return ", ".join(f"User-agent: {a}" for a in self.agents) or "no user-agent"


@dataclass(frozen=True)
class Decision:
    """Whether ``token`` may fetch ``path``, and the rule or status that decided it."""

    allowed: bool
    token: str
    path: str
    rule: Rule | None = None
    group: str = ""
    reason: str = ""

    def explain(self) -> str:
        if self.rule is not None:
            return f'line {self.rule.line} "{self.rule.text}" ({self.group})'
        return self.reason


class RobotsTxt:
    """A parsed robots.txt, or the allow-all / disallow-all state a fetch result implies."""

    def __init__(
        self,
        groups: list[Group] | None = None,
        sitemaps: list[str] | None = None,
        *,
        mode: Mode = "rules",
        reason: str = "",
        status: int | None = None,
        url: str = "",
        truncated: bool = False,
        ignored_rules: list[int] | None = None,
    ) -> None:
        self.groups = groups or []
        self.sitemaps = sitemaps or []
        self.mode: Mode = mode
        self.reason = reason
        self.status = status
        self.url = url
        self.truncated = truncated
        self.ignored_rules = ignored_rules or []  # line numbers of rules that came before any group

    # -- construction ---------------------------------------------------------------------------------

    @classmethod
    def parse(cls, text: str, *, url: str = "", status: int | None = None) -> RobotsTxt:
        raw = text.encode("utf-8", "surrogatepass")
        truncated = len(raw) > MAX_BYTES
        if truncated:
            text = raw[:MAX_BYTES].decode("utf-8", "ignore")
        if text.startswith("﻿"):
            text = text[1:]
        groups: list[Group] = []
        sitemaps: list[str] = []
        ignored: list[int] = []
        current: Group | None = None
        in_rules = False
        for number, line in enumerate(_LINES.split(text), start=1):
            content = line.split("#", 1)[0].strip()
            key, sep, value = content.partition(":")
            if not sep:
                continue
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if current is None or in_rules:
                    current = Group(agents=[], line=number)
                    groups.append(current)
                    in_rules = False
                current.agents.append(value)
            elif key in ("allow", "disallow"):
                if current is None:
                    ignored.append(number)
                    continue
                in_rules = True
                if value:  # an empty pattern matches nothing
                    current.rules.append(
                        Rule(
                            allow=key == "allow",
                            pattern=normalize(value, pattern=True),
                            line=number,
                            text=f"{key.capitalize()}: {value}",
                        )
                    )
            elif key == "sitemap" and value:
                sitemaps.append(value)
            # any other record is ignored and does not end the group (RFC 9309 section 2.2.4)
        return cls(
            groups,
            sitemaps,
            mode="rules",
            status=status,
            url=url,
            truncated=truncated,
            ignored_rules=ignored,
        )

    @classmethod
    def from_fetch(cls, fetched: Fetched) -> RobotsTxt:
        """Apply RFC 9309 section 2.3.1 to a fetch result."""
        status = fetched.status
        if fetched.error.startswith("TooManyRedirects"):
            return cls(
                mode="allow-all",
                status=status,
                url=fetched.url,
                reason="robots.txt redirected more than five times, so crawlers may treat it as unavailable "
                "and access everything",
            )
        if fetched.error or status == 0:
            return cls(
                mode="disallow-all",
                status=status,
                url=fetched.url,
                reason=f"robots.txt was unreachable ({fetched.error or 'no response'}), so crawlers must "
                "assume everything is disallowed",
            )
        if 200 <= status < 300:
            return cls.parse(fetched.text, url=fetched.url, status=status)
        if 300 <= status < 500:
            return cls(
                mode="allow-all",
                status=status,
                url=fetched.url,
                reason=f"robots.txt returned HTTP {status}, which RFC 9309 treats as unavailable, so "
                "crawlers may access everything",
            )
        return cls(
            mode="disallow-all",
            status=status,
            url=fetched.url,
            reason=f"robots.txt returned HTTP {status}, so crawlers must assume everything is disallowed",
        )

    # -- queries --------------------------------------------------------------------------------------

    def group_for(self, token: str) -> Group | None:
        """The merged group that applies to ``token``, the merged ``*`` group, or ``None``."""
        wanted = token.strip().lower()
        matched = [g for g in self.groups if wanted in g.tokens]
        fallback = False
        if not matched:
            matched = [g for g in self.groups if "*" in g.tokens]
            fallback = True
        if not matched:
            return None
        key = "*" if fallback else wanted
        agents: list[str] = []
        for g in matched:
            for agent in g.agents:
                if product_token(agent) == key and agent not in agents:
                    agents.append(agent)
        rules = sorted((r for g in matched for r in g.rules), key=lambda r: r.line)
        return Group(agents=agents, rules=rules, line=matched[0].line, fallback=fallback)

    def decide(self, token: str, path_or_url: str = "/") -> Decision:
        path = path_of(path_or_url)
        if self.mode != "rules":
            return Decision(allowed=self.mode == "allow-all", token=token, path=path, reason=self.reason)
        if path.split("?", 1)[0] == "/robots.txt":
            return Decision(True, token, path, reason="/robots.txt is always allowed")
        group = self.group_for(token)
        if group is None:
            return Decision(True, token, path, reason=f"no group names {token} and there is no * group")
        target = normalize(path)
        best: Rule | None = None
        for rule in group.rules:
            if not rule.matches(target):
                continue
            if (
                best is None
                or rule.length > best.length
                or (rule.length == best.length and rule.allow and not best.allow)
            ):
                best = rule
        if best is None:
            return Decision(
                True, token, path, group=group.label(), reason=f"no rule in {group.label()} matches"
            )
        return Decision(best.allow, token, path, rule=best, group=group.label())

    def allowed(self, token: str, path_or_url: str = "/") -> bool:
        return self.decide(token, path_or_url).allowed
