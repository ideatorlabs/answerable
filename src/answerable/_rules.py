"""Rule tables: every check module keeps one ``RULES`` dict of ``rule_id -> (severity, source, checked)``.

A finding is always built from that table, so no rule can ship without a public source and the date the
source was last read. Rules that are house practice rather than a published standard point at the method page.
"""

from __future__ import annotations

from .findings import Finding, Severity

METHOD_URL = "https://ideatorlabs.github.io/answerable/method/"
CHECKED = "2026-12-04"

RuleTable = dict[str, tuple[Severity, str, str]]


def make_finding(
    rules: RuleTable,
    rule: str,
    message: str,
    *,
    url: str = "",
    evidence: str = "",
    fix: str = "",
    source: str = "",
    checked: str = "",
    severity: Severity | None = None,
) -> Finding:
    """Build a finding for ``rule`` from ``rules``. ``source``/``checked``/``severity`` override the table."""
    default_severity, default_source, default_checked = rules[rule]
    return Finding(
        rule=rule,
        severity=severity or default_severity,
        message=message,
        url=url,
        evidence=evidence,
        source=source or default_source,
        checked=checked or default_checked,
        fix=fix,
    )
