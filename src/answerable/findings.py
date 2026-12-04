"""The one shape every check reports in.

Answerable does not compute a score. A score hides which fact it rests on and how old that fact is.
Every check returns findings instead: what was seen, where, how much it matters, and the rule's source
with the date that source was last checked. A report is a list of findings plus what could not be verified.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

Severity = Literal["error", "warning", "info"]
SEVERITY_ORDER: dict[str, int] = {"error": 0, "warning": 1, "info": 2}


@dataclass(frozen=True)
class Finding:
    """One observation.

    ``rule`` is a stable id such as ``robots.ai-search-blocked``. ``source`` is the public page the rule
    rests on (a standard, a vendor's documentation), and ``checked`` the date that page was last read for
    this rule.
    ``evidence`` quotes what was seen (a header, a line of robots.txt, an element), never a judgement.
    """

    rule: str
    severity: Severity
    message: str
    url: str = ""
    evidence: str = ""
    source: str = ""
    checked: str = ""
    fix: str = ""

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class Report:
    """Findings from one run, plus the things the run could not verify (never silently skipped)."""

    target: str
    findings: list[Finding] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    started: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def add(self, findings: Iterable[Finding]) -> None:
        self.findings.extend(findings)

    def could_not_verify(self, what: str) -> None:
        if what not in self.unverified:
            self.unverified.append(what)

    def counts(self) -> dict[str, int]:
        out = {"error": 0, "warning": 0, "info": 0}
        for f in self.findings:
            out[f.severity] += 1
        return out

    def sorted(self) -> list[Finding]:
        return sorted(self.findings, key=lambda f: (SEVERITY_ORDER[f.severity], f.rule, f.url))

    def as_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "started": self.started,
            "checks": self.checks,
            "counts": self.counts(),
            "findings": [f.as_dict() for f in self.sorted()],
            "unverified": self.unverified,
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2, ensure_ascii=False)

    def to_markdown(self) -> str:
        c = self.counts()
        lines = [
            f"# Answerable report: {self.target}",
            "",
            f"Run {self.started}. Checks: {', '.join(self.checks) or 'none'}.",
            f"Errors {c['error']}, warnings {c['warning']}, info {c['info']}.",
            "",
        ]
        for severity in ("error", "warning", "info"):
            group = [f for f in self.sorted() if f.severity == severity]
            if not group:
                continue
            lines += [f"## {severity.capitalize()}s", ""]
            for f in group:
                where = f" ({f.url})" if f.url else ""
                lines.append(f"- **{f.rule}**{where}: {f.message}")
                if f.evidence:
                    lines.append(f"  - Seen: `{_one_line(f.evidence)}`")
                if f.fix:
                    lines.append(f"  - Fix: {f.fix}")
                if f.source:
                    checked = f", checked {f.checked}" if f.checked else ""
                    lines.append(f"  - Source: {f.source}{checked}")
            lines.append("")
        if self.unverified:
            lines += ["## Could not verify", ""]
            lines += [f"- {item}" for item in self.unverified]
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def exit_code(self, fail_on: str = "error") -> int:
        """0 when nothing at or above ``fail_on`` was found, else 1 (for CI)."""
        if fail_on == "never":
            return 0
        limit = SEVERITY_ORDER[fail_on]
        return int(any(SEVERITY_ORDER[f.severity] <= limit for f in self.findings))


def _one_line(text: str, limit: int = 160) -> str:
    text = " ".join(text.split()).replace("`", "'")
    return text if len(text) <= limit else text[: limit - 1] + "…"
