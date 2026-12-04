"""Page speed from PageSpeed Insights v5, or from a local ``lighthouse`` run.

Field data (real Chrome users, 75th percentile) is reported when the API has it; lab metrics always. No
category score is reported: they are a weighted blend, and Answerable shows the measurements and the failed
audits instead. Quota errors, rate limits and server errors become "could not verify"; nothing is retried.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import httpx

from ._rules import CHECKED, RuleTable, make_finding
from .findings import Finding, Report

PSI_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
PSI_DOC = "https://developers.google.com/speed/docs/insights/v5/get-started"
VITALS_DOC = "https://web.dev/articles/vitals"
CATEGORIES: tuple[str, ...] = ("performance", "accessibility", "best-practices", "seo")
STRATEGIES = ("mobile", "desktop")

RULES: RuleTable = {
    "speed.cwv-poor": ("warning", VITALS_DOC, CHECKED),
    "speed.cwv-needs-improvement": ("info", VITALS_DOC, CHECKED),
    "speed.no-field-data": ("info", PSI_DOC, CHECKED),
    "speed.audit-failed": ("info", PSI_DOC, CHECKED),
}

# PageSpeed Insights field metric keys -> (short name, unit, divisor for display)
FIELD_METRICS: dict[str, tuple[str, str, float]] = {
    "LARGEST_CONTENTFUL_PAINT_MS": ("LCP", "s", 1000.0),
    "INTERACTION_TO_NEXT_PAINT": ("INP", "ms", 1.0),
    "CUMULATIVE_LAYOUT_SHIFT_SCORE": ("CLS", "", 100.0),
    "FIRST_CONTENTFUL_PAINT_MS": ("FCP", "s", 1000.0),
    "EXPERIMENTAL_TIME_TO_FIRST_BYTE": ("TTFB", "s", 1000.0),
}
CORE_VITALS = {"LCP", "INP", "CLS"}
LAB_AUDITS = (
    "largest-contentful-paint",
    "cumulative-layout-shift",
    "total-blocking-time",
    "first-contentful-paint",
    "speed-index",
    "server-response-time",
)


@dataclass
class FieldMetric:
    name: str
    percentile: float  # as the API reports it (CLS is multiplied by 100)
    category: str  # FAST | AVERAGE | SLOW

    @property
    def display(self) -> str:
        for short, unit, div in FIELD_METRICS.values():
            if short == self.name:
                value = self.percentile / div
                if unit == "s":
                    return f"{value:.1f} s"
                if unit == "ms":
                    return f"{value:.0f} ms"
                return f"{value:.2f}"
        return str(self.percentile)  # pragma: no cover - names always come from FIELD_METRICS


@dataclass
class LabMetric:
    id: str
    title: str
    value: float | None
    display: str


@dataclass
class SpeedResult:
    url: str
    strategy: str
    runner: str  # pagespeed | lighthouse
    report: Report
    field: list[FieldMetric] = dataclasses.field(default_factory=list)
    origin_field: list[FieldMetric] = dataclasses.field(default_factory=list)
    lab: list[LabMetric] = dataclasses.field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "strategy": self.strategy,
            "runner": self.runner,
            "field": [asdict(m) | {"display": m.display} for m in self.field],
            "origin_field": [asdict(m) | {"display": m.display} for m in self.origin_field],
            "lab": [asdict(m) for m in self.lab],
            "report": self.report.as_dict(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    def to_markdown(self) -> str:
        lines = [f"# Speed: {self.url} ({self.strategy}, {self.runner})", ""]
        for title, metrics in (
            ("Field data, this URL", self.field),
            ("Field data, whole origin", self.origin_field),
        ):
            if metrics:
                lines += [
                    f"## {title} (75th percentile)",
                    "",
                    "| Metric | Value | Category |",
                    "|---|---|---|",
                ]
                lines += [f"| {m.name} | {m.display} | {m.category} |" for m in metrics]
                lines.append("")
        if self.lab:
            lines += ["## Lab", "", "| Metric | Value |", "|---|---|"]
            lines += [f"| {m.title} | {m.display} |" for m in self.lab]
            lines.append("")
        return "\n".join(lines) + "\n" + self.report.to_markdown()


def run_pagespeed(
    url: str,
    *,
    client: httpx.Client,
    strategy: str = "mobile",
    categories: Sequence[str] = CATEGORIES,
    api_key: str = "",
    endpoint: str = PSI_ENDPOINT,
) -> SpeedResult:
    """One PageSpeed Insights request. Never retries; failures land in ``report.unverified``."""
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy must be one of {', '.join(STRATEGIES)}")
    report = Report(target=url, checks=[f"pagespeed ({strategy})"])
    result = SpeedResult(url=url, strategy=strategy, runner="pagespeed", report=report)
    params: list[tuple[str, str | int | float | bool | None]] = [("url", url), ("strategy", strategy)]
    params += [("category", c.upper().replace("-", "_")) for c in categories]
    if api_key:
        params.append(("key", api_key))
    try:
        response = client.get(endpoint, params=params)
    except httpx.HTTPError as exc:
        report.could_not_verify(f"PageSpeed Insights: could not reach the API ({type(exc).__name__})")
        return result
    status = response.status_code
    if status == 429:
        report.could_not_verify("PageSpeed Insights: quota or rate limit reached (HTTP 429); try later")
        return result
    if status >= 500:
        report.could_not_verify(f"PageSpeed Insights: the API had a server error (HTTP {status}); try later")
        return result
    try:
        data = response.json()
    except ValueError:
        report.could_not_verify(f"PageSpeed Insights: the reply was not JSON (HTTP {status})")
        return result
    if status >= 400 or not isinstance(data, dict):
        message = ""
        if isinstance(data, dict) and isinstance(data.get("error"), Mapping):
            message = str(data["error"].get("message", ""))
        report.could_not_verify(f"PageSpeed Insights: HTTP {status}{': ' + message if message else ''}")
        return result

    result.field = _field(data.get("loadingExperience"))
    result.origin_field = _field(data.get("originLoadingExperience"))
    if result.field:
        _field_findings(result.field, url, report)
    else:
        source = "origin" if result.origin_field else "none"
        report.add(
            [
                _f(
                    "speed.no-field-data",
                    "No real-user field data for this URL; the numbers below are lab measurements",
                    url,
                    f"loadingExperience: none, origin data: {source}",
                    "Field data appears once enough Chrome users visit; until then use lab numbers and the "
                    "Search Console Core Web Vitals report.",
                )
            ]
        )
    lhr = data.get("lighthouseResult")
    if isinstance(lhr, Mapping):
        _parse_lighthouse(lhr, result, categories)
    else:
        report.could_not_verify("PageSpeed Insights: no Lighthouse result in the reply")
    return result


Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def run_lighthouse(
    url: str,
    *,
    strategy: str = "mobile",
    categories: Sequence[str] = CATEGORIES,
    which: Callable[[str], str | None] = shutil.which,
    runner: Runner = subprocess.run,
    timeout: float = 300.0,
) -> SpeedResult:
    """Run a local ``lighthouse`` CLI if it is on PATH (lab data only)."""
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy must be one of {', '.join(STRATEGIES)}")
    report = Report(target=url, checks=[f"lighthouse local ({strategy})"])
    result = SpeedResult(url=url, strategy=strategy, runner="lighthouse", report=report)
    binary = which("lighthouse")
    if not binary:
        report.could_not_verify("Local Lighthouse: the 'lighthouse' command is not on PATH")
        return result
    cmd = [
        binary,
        url,
        "--output=json",
        "--output-path=stdout",
        "--quiet",
        "--chrome-flags=--headless=new",
        f"--only-categories={','.join(categories)}",
    ]
    if strategy == "desktop":
        cmd.append("--preset=desktop")
    try:
        done = runner(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.could_not_verify(f"Local Lighthouse: could not run ({type(exc).__name__})")
        return result
    if done.returncode != 0:
        tail = (done.stderr or "").strip().splitlines()[-1:] or ["no error output"]
        report.could_not_verify(f"Local Lighthouse: exited with {done.returncode} ({tail[0][:200]})")
        return result
    try:
        lhr = json.loads(done.stdout)
    except ValueError:
        report.could_not_verify("Local Lighthouse: output was not JSON")
        return result
    if not isinstance(lhr, Mapping):
        report.could_not_verify("Local Lighthouse: output was not a Lighthouse result")
        return result
    _parse_lighthouse(lhr, result, categories)
    return result


def _field(block: Any) -> list[FieldMetric]:
    if not isinstance(block, Mapping):
        return []
    metrics = block.get("metrics")
    if not isinstance(metrics, Mapping):
        return []
    out: list[FieldMetric] = []
    for key, (short, _, _) in FIELD_METRICS.items():
        m = metrics.get(key)
        if isinstance(m, Mapping) and isinstance(m.get("percentile"), (int, float)):
            out.append(FieldMetric(short, float(m["percentile"]), str(m.get("category", ""))))
    return out


def _field_findings(metrics: list[FieldMetric], url: str, report: Report) -> None:
    for m in metrics:
        if m.name not in CORE_VITALS:
            continue
        evidence = f"{m.name} {m.display} at the 75th percentile, category {m.category}"
        if m.category == "SLOW":
            report.add(
                [
                    _f(
                        "speed.cwv-poor",
                        f"{m.name} is poor for real users",
                        url,
                        evidence,
                        f"Find what delays {m.name} in the lab audits and fix the largest item first.",
                    )
                ]
            )
        elif m.category == "AVERAGE":
            report.add(
                [
                    _f(
                        "speed.cwv-needs-improvement",
                        f"{m.name} needs improvement for real users",
                        url,
                        evidence,
                        f"Look at the lab audits that affect {m.name}.",
                    )
                ]
            )


def _parse_lighthouse(lhr: Mapping[str, Any], result: SpeedResult, categories: Sequence[str]) -> None:
    audits = lhr.get("audits")
    if not isinstance(audits, Mapping):
        result.report.could_not_verify("Lighthouse result had no audits")
        return
    for audit_id in LAB_AUDITS:
        a = audits.get(audit_id)
        if isinstance(a, Mapping):
            value = a.get("numericValue")
            result.lab.append(
                LabMetric(
                    id=audit_id,
                    title=str(a.get("title", audit_id)),
                    value=float(value) if isinstance(value, (int, float)) else None,
                    display=str(a.get("displayValue", "")),
                )
            )
    cats = lhr.get("categories")
    if not isinstance(cats, Mapping):
        return
    for cat_id in categories:
        if cat_id == "performance":
            continue  # its metrics are listed above
        cat = cats.get(cat_id)
        if not isinstance(cat, Mapping):
            result.report.could_not_verify(f"Lighthouse returned no {cat_id} audits")
            continue
        for ref in cat.get("auditRefs") or []:
            a = audits.get(ref.get("id")) if isinstance(ref, Mapping) else None
            if not isinstance(a, Mapping):
                continue
            if a.get("scoreDisplayMode") == "binary" and a.get("score") == 0:
                result.report.add(
                    [
                        _f(
                            "speed.audit-failed",
                            f"Lighthouse {cat.get('title', cat_id)} audit failed: "
                            f"{a.get('title', ref.get('id'))}",
                            result.url,
                            str(ref.get("id")),
                            "See the audit's own help text in a Lighthouse report for the steps.",
                        )
                    ]
                )


def _f(rule: str, message: str, url: str, evidence: str, fix: str) -> Finding:
    return make_finding(RULES, rule, message, url=url, evidence=evidence, fix=fix)
