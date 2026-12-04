from __future__ import annotations

import json
import subprocess
from typing import Any

import httpx
import pytest

from answerable.pagespeed import PSI_ENDPOINT, run_lighthouse, run_pagespeed

URL = "https://example.com/"

LHR: dict[str, Any] = {
    "audits": {
        "largest-contentful-paint": {
            "title": "Largest Contentful Paint",
            "numericValue": 3100.5,
            "displayValue": "3.1 s",
        },
        "cumulative-layout-shift": {
            "title": "Cumulative Layout Shift",
            "numericValue": 0.02,
            "displayValue": "0.02",
        },
        "total-blocking-time": {"title": "Total Blocking Time", "numericValue": None, "displayValue": ""},
        "document-title": {
            "title": "Document has a `<title>` element",
            "score": 1,
            "scoreDisplayMode": "binary",
        },
        "meta-description": {
            "title": "Document does not have a meta description",
            "score": 0,
            "scoreDisplayMode": "binary",
        },
        "image-alt": {
            "title": "Image elements do not have `[alt]`",
            "score": 0,
            "scoreDisplayMode": "binary",
        },
        "font-size": {"title": "Font sizes", "score": 0.5, "scoreDisplayMode": "numeric"},
    },
    "categories": {
        "performance": {
            "title": "Performance",
            "score": 0.5,
            "auditRefs": [{"id": "largest-contentful-paint"}],
        },
        "seo": {
            "title": "SEO",
            "score": 0.8,
            "auditRefs": [
                {"id": "document-title"},
                {"id": "meta-description"},
                {"id": "font-size"},
                {"id": "gone"},
            ],
        },
        "accessibility": {"title": "Accessibility", "score": 0.9, "auditRefs": [{"id": "image-alt"}, "junk"]},
    },
}

PSI = {
    "loadingExperience": {
        "metrics": {
            "LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 4200, "category": "SLOW"},
            "INTERACTION_TO_NEXT_PAINT": {"percentile": 250, "category": "AVERAGE"},
            "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 5, "category": "FAST"},
            "FIRST_CONTENTFUL_PAINT_MS": {"percentile": 1900, "category": "AVERAGE"},
            "EXPERIMENTAL_TIME_TO_FIRST_BYTE": {"percentile": "n/a"},
        }
    },
    "originLoadingExperience": {
        "metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 2000, "category": "FAST"}}
    },
    "lighthouseResult": LHR,
}


def mock(status: int, body: Any = None, seen: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_field_and_lab_data_with_findings() -> None:
    seen: list[httpx.Request] = []
    result = run_pagespeed(URL, client=mock(200, PSI, seen), strategy="desktop", api_key="test-key")
    params = seen[0].url.params
    assert str(seen[0].url).startswith(PSI_ENDPOINT)
    assert params["url"] == URL and params["strategy"] == "desktop" and params["key"] == "test-key"
    assert params.get_list("category") == ["PERFORMANCE", "ACCESSIBILITY", "BEST_PRACTICES", "SEO"]

    assert [(m.name, m.display, m.category) for m in result.field] == [
        ("LCP", "4.2 s", "SLOW"),
        ("INP", "250 ms", "AVERAGE"),
        ("CLS", "0.05", "FAST"),
        ("FCP", "1.9 s", "AVERAGE"),
    ]
    assert [m.name for m in result.origin_field] == ["LCP"]
    assert [(m.id, m.value, m.display) for m in result.lab] == [
        ("largest-contentful-paint", 3100.5, "3.1 s"),
        ("cumulative-layout-shift", 0.02, "0.02"),
        ("total-blocking-time", None, ""),
    ]
    rules = [(f.rule, f.severity) for f in result.report.findings]
    assert rules == [
        ("speed.cwv-poor", "warning"),
        ("speed.cwv-needs-improvement", "info"),
        ("speed.audit-failed", "info"),
        ("speed.audit-failed", "info"),
    ]
    assert result.report.findings[0].evidence == "LCP 4.2 s at the 75th percentile, category SLOW"
    assert "SEO audit failed: Document does not have a meta description" in result.report.findings[3].message
    assert any("best-practices" in u for u in result.report.unverified)


def test_output_has_no_scores() -> None:
    result = run_pagespeed(URL, client=mock(200, PSI))
    md = result.to_markdown()
    assert "| LCP | 4.2 s | SLOW |" in md and "| Largest Contentful Paint | 3.1 s |" in md
    assert "Field data, whole origin" in md
    data = json.loads(result.to_json())
    assert data["field"][0]["display"] == "4.2 s"
    assert "score" not in json.dumps({k: v for k, v in data.items() if k != "report"})


def test_no_field_data_is_info() -> None:
    result = run_pagespeed(URL, client=mock(200, {"lighthouseResult": LHR}))
    assert result.report.findings[0].rule == "speed.no-field-data"
    assert "origin data: none" in result.report.findings[0].evidence
    assert result.field == [] and result.lab


@pytest.mark.parametrize(
    ("status", "body", "expect"),
    [
        (429, {"error": {"message": "Quota exceeded"}}, "HTTP 429"),
        (500, "oops", "server error (HTTP 500)"),
        (503, {}, "server error (HTTP 503)"),
        (
            400,
            {"error": {"message": "Lighthouse returned error: NO_FCP"}},
            "HTTP 400: Lighthouse returned error",
        ),
        (404, [], "HTTP 404"),
        (200, "<html>", "not JSON"),
        (200, {"loadingExperience": {"metrics": "x"}}, "no Lighthouse result"),
        (200, {"lighthouseResult": {"audits": []}}, "no audits"),
    ],
)
def test_failures_become_could_not_verify(status: int, body: Any, expect: str) -> None:
    seen: list[httpx.Request] = []
    result = run_pagespeed(URL, client=mock(status, body, seen))
    assert len(seen) == 1  # never retried
    assert any(expect in u for u in result.report.unverified), result.report.unverified
    assert result.lab == []


def test_network_error_and_bad_strategy() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    result = run_pagespeed(URL, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert "could not reach" in result.report.unverified[0]
    with pytest.raises(ValueError):
        run_pagespeed(URL, client=mock(200, PSI), strategy="tablet")
    with pytest.raises(ValueError):
        run_lighthouse(URL, strategy="tablet")


def test_lab_only_category_without_categories_block() -> None:
    result = run_pagespeed(URL, client=mock(200, {"lighthouseResult": {"audits": LHR["audits"]}}))
    assert len(result.lab) == 3 and result.report.unverified == []


# ---------------------------------------------------------------------------- local lighthouse


def fake_runner(returncode: int = 0, stdout: str = "", stderr: str = "", calls: list | None = None) -> Any:
    def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if calls is not None:
            calls.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    return run


def test_lighthouse_missing_is_could_not_verify() -> None:
    result = run_lighthouse(URL, which=lambda name: None)
    assert result.report.unverified == ["Local Lighthouse: the 'lighthouse' command is not on PATH"]


def test_lighthouse_runs_and_parses() -> None:
    calls: list[list[str]] = []
    result = run_lighthouse(
        URL,
        strategy="desktop",
        which=lambda name: "/opt/bin/lighthouse",
        runner=fake_runner(stdout=json.dumps(LHR), calls=calls),
    )
    cmd = calls[0]
    assert cmd[:2] == ["/opt/bin/lighthouse", URL] and "--preset=desktop" in cmd
    assert "--output=json" in cmd and "--output-path=stdout" in cmd
    assert result.runner == "lighthouse" and len(result.lab) == 3
    assert [f.rule for f in result.report.findings] == ["speed.audit-failed", "speed.audit-failed"]
    assert "(desktop, lighthouse)" in result.to_markdown()


@pytest.mark.parametrize(
    ("runner", "expect"),
    [
        (fake_runner(1, stderr="line one\nChrome not found"), "exited with 1 (Chrome not found)"),
        (fake_runner(2), "exited with 2 (no error output)"),
        (fake_runner(stdout="not json"), "not JSON"),
        (fake_runner(stdout="[1]"), "not a Lighthouse result"),
    ],
)
def test_lighthouse_failures(runner: Any, expect: str) -> None:
    result = run_lighthouse(URL, which=lambda name: "lighthouse", runner=runner)
    assert expect in result.report.unverified[0]


def test_lighthouse_timeout() -> None:
    def slow(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd, 1)

    result = run_lighthouse(URL, which=lambda name: "lighthouse", runner=slow)
    assert "TimeoutExpired" in result.report.unverified[0]
