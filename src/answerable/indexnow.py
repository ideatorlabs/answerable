"""Tell IndexNow-participating search engines that URLs changed (https://www.indexnow.org/documentation).

The default is a dry run: Answerable builds the request and shows it, and sends nothing. With
``dry_run=False`` it first checks that the key file is reachable on the site and contains the key, then POSTs
the URLs in batches of at most 10,000 per host. One submission is shared among the participating engines.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from ._rules import CHECKED, RuleTable, make_finding
from .findings import Finding, Report
from .http import fetch

DEFAULT_ENDPOINT = "https://api.indexnow.org/indexnow"
DOC = "https://www.indexnow.org/documentation"
MAX_URLS = 10_000
KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")
CONTENT_TYPE = "application/json; charset=utf-8"

RULES: RuleTable = {
    "indexnow.invalid-key": ("error", DOC, CHECKED),
    "indexnow.invalid-url": ("error", DOC, CHECKED),
    "indexnow.key-location-scope": ("error", DOC, CHECKED),
    "indexnow.key-file": ("error", DOC, CHECKED),
    "indexnow.submitted": ("info", DOC, CHECKED),
    "indexnow.rejected": ("error", DOC, CHECKED),
    "indexnow.rate-limited": ("warning", DOC, CHECKED),
}

STATUS_MESSAGES: dict[int, str] = {
    200: "OK: the URLs were submitted",
    202: "Accepted: the URLs were received; the key is still being validated",
    400: "Bad request: the request format is invalid",
    403: "Forbidden: the key is not valid (key file not found, or it does not contain the key)",
    422: "Unprocessable: the URLs are not on this host, or the key does not match the protocol",
    429: "Too many requests: the engine suspects spam; wait before sending again",
}


def valid_key(key: str) -> bool:
    """8 to 128 characters of a-z, A-Z, 0-9 and dashes."""
    return bool(KEY_RE.fullmatch(key or ""))


def generate_key(length: int = 32) -> str:
    """A random hexadecimal key (lowercase letters and digits)."""
    if not 8 <= length <= 128:
        raise ValueError("an IndexNow key is 8 to 128 characters")
    return secrets.token_hex((length + 1) // 2)[:length]


def key_file_url(host: str, key: str, key_location: str = "", scheme: str = "https") -> str:
    return key_location or f"{scheme}://{host}/{key}.txt"


@dataclass(frozen=True)
class IndexNowRequest:
    endpoint: str
    host: str
    key: str
    urls: tuple[str, ...]
    key_location: str = ""
    scheme: str = "https"

    def body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"host": self.host, "key": self.key}
        if self.key_location:
            body["keyLocation"] = self.key_location
        body["urlList"] = list(self.urls)
        return body

    def describe(self) -> str:
        """The request as it would go on the wire."""
        return (
            f"POST {self.endpoint}\nContent-Type: {CONTENT_TYPE}\n\n"
            + json.dumps(self.body(), indent=2, ensure_ascii=False)
            + "\n"
        )


def plan(
    urls: Iterable[str],
    key: str,
    *,
    endpoint: str = DEFAULT_ENDPOINT,
    key_location: str = "",
) -> tuple[list[IndexNowRequest], list[Finding]]:
    """Validate and group URLs into requests (one host per request, at most 10,000 URLs each)."""
    findings: list[Finding] = []
    if not valid_key(key):
        findings.append(
            _f(
                "indexnow.invalid-key",
                "The key must be 8 to 128 characters of letters, digits and dashes",
                "",
                f"{len(key or '')} characters",
                "Create one with 'answerable init' or any random hex string of 32 characters.",
            )
        )
        return [], findings
    scope_host = scope_path = ""
    if key_location:
        loc = urlsplit(key_location)
        if loc.scheme not in ("http", "https") or not loc.hostname:
            findings.append(
                _f(
                    "indexnow.key-location-scope",
                    "keyLocation must be an absolute http(s) URL",
                    key_location,
                    key_location,
                    "Use the full URL of the key file, such as https://example.com/keys/<key>.txt.",
                )
            )
            return [], findings
        scope_host = loc.hostname.lower()
        scope_path = loc.path.rsplit("/", 1)[0] + "/"

    groups: dict[tuple[str, str], list[str]] = {}
    for raw in urls:
        url = raw.strip()
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            findings.append(
                _f(
                    "indexnow.invalid-url",
                    "Not an absolute http(s) URL",
                    url,
                    url,
                    "Submit full URLs such as https://example.com/page.",
                )
            )
            continue
        host = parts.hostname.lower()
        if scope_host and (host != scope_host or not (parts.path or "/").startswith(scope_path)):
            findings.append(
                _f(
                    "indexnow.key-location-scope",
                    f"Outside the key file's scope ({scope_host}{scope_path})",
                    url,
                    url,
                    "Put the key file at the site root, or submit only URLs under its folder.",
                )
            )
            continue
        bucket = groups.setdefault((parts.scheme, host), [])
        if url not in bucket:
            bucket.append(url)

    requests: list[IndexNowRequest] = []
    for (scheme, host), items in groups.items():
        for i in range(0, len(items), MAX_URLS):
            requests.append(
                IndexNowRequest(
                    endpoint=endpoint,
                    host=host,
                    key=key,
                    urls=tuple(items[i : i + MAX_URLS]),
                    key_location=key_location,
                    scheme=scheme,
                )
            )
    return requests, findings


def verify_key_file(client: httpx.Client, request: IndexNowRequest) -> Finding | None:
    """None when the key file answers 2xx and holds exactly the key, else a finding saying what is wrong."""
    url = key_file_url(request.host, request.key, request.key_location, request.scheme)
    got = fetch(client, url, max_body=4096)
    if not got.ok:
        seen = got.error or f"HTTP {got.status}"
        return _f(
            "indexnow.key-file",
            "The key file is not reachable",
            url,
            seen,
            f"Serve a UTF-8 text file at {url} containing only the key.",
        )
    if got.text.strip().lstrip("﻿") != request.key:
        return _f(
            "indexnow.key-file",
            "The key file does not contain the key",
            url,
            got.text[:80],
            "Make the file's only content the key, exactly.",
        )
    return None


def submit(
    urls: Sequence[str],
    key: str,
    *,
    client: httpx.Client,
    endpoint: str = DEFAULT_ENDPOINT,
    key_location: str = "",
    dry_run: bool = True,
    verify_key: bool = True,
) -> Report:
    """Validate, check the key file, then POST. With ``dry_run`` (the default) nothing is fetched or sent."""
    requests, findings = plan(urls, key, endpoint=endpoint, key_location=key_location)
    report = Report(target=endpoint, checks=["indexnow (dry run)" if dry_run else "indexnow"])
    report.add(findings)
    if dry_run:
        return report
    for req in requests:
        if verify_key:
            problem = verify_key_file(client, req)
            if problem:
                report.add([problem])
                report.could_not_verify(f"{req.host}: {len(req.urls)} URLs not sent (key file check failed)")
                continue
        try:
            response = client.post(
                endpoint,
                content=json.dumps(req.body()).encode("utf-8"),
                headers={"Content-Type": CONTENT_TYPE},
            )
        except httpx.HTTPError as exc:
            report.could_not_verify(f"{req.host}: could not reach {endpoint} ({type(exc).__name__})")
            continue
        status = response.status_code
        message = STATUS_MESSAGES.get(status, f"HTTP {status}")
        evidence = f"HTTP {status}, {len(req.urls)} URLs for {req.host}"
        if status in (200, 202):
            report.add([_f("indexnow.submitted", message, endpoint, evidence, "")])
        elif status == 429:
            report.add(
                [
                    _f(
                        "indexnow.rate-limited",
                        message,
                        endpoint,
                        evidence,
                        "Send fewer, larger batches less often.",
                    )
                ]
            )
            report.could_not_verify("remaining batches not sent after HTTP 429")
            break
        elif status in (400, 403, 422):
            report.add([_f("indexnow.rejected", message, endpoint, evidence, _fix_for(status))])
        else:
            report.could_not_verify(f"{req.host}: {endpoint} answered {message}")
    return report


def _fix_for(status: int) -> str:
    return {
        400: "Check the URLs and the JSON body.",
        403: "Check the key file URL returns the key, then send again.",
        422: "Submit only URLs on the host named in the request, with the matching key.",
    }[status]


def _f(rule: str, message: str, url: str, evidence: str, fix: str) -> Finding:
    return make_finding(RULES, rule, message, url=url, evidence=evidence, fix=fix)
