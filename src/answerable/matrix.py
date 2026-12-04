"""The AI-answer test log: ask the same questions in the same words, write down what each engine said.

Rows are JSON Lines, one answer per line::

    {"date": "2026-12-04", "engine": "chatgpt", "mode": "chat", "language": "en", "location": "",
     "query": "...", "named": true, "position": 2, "described": "...", "accurate": "unknown",
     "competitors": ["Sample Store"], "cited_urls": ["https://example.com/guide"], "source": "manual"}

``summary`` reports counts and rates per engine and month. It never folds them into one score: a score would
hide which engine changed and why.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from .content import split_sentences

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised on 3.10 only
    import tomli as tomllib

ACCURACY = ("yes", "no", "partly", "unknown")


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    language: str = ""
    location: str = ""
    notes: str = ""


def load_questions(path: str | Path) -> list[Question]:
    """Read a question set. Either ``[[question]]`` tables (id, text, language, location, notes) or a plain
    ``questions = ["...", ...]`` list. Wording is used exactly as written."""
    with Path(path).open("rb") as fh:
        data = tomllib.load(fh)
    return parse_questions(data)


def parse_questions(data: Mapping[str, Any]) -> list[Question]:
    out: list[Question] = []
    seen: set[str] = set()
    plain = data.get("questions", [])
    tables = data.get("question", [])
    if not isinstance(plain, list) or not isinstance(tables, list):
        raise ValueError("questions must be a list of strings and [[question]] an array of tables")
    for item in plain:
        if not isinstance(item, str):
            raise ValueError("questions must be a list of strings")
        out.append(Question(id=f"q{len(out) + 1}", text=item.strip()))
    for t in tables:
        if not isinstance(t, Mapping) or not isinstance(t.get("text"), str) or not t["text"].strip():
            raise ValueError("each [[question]] needs a text")
        out.append(
            Question(
                id=str(t.get("id") or f"q{len(out) + 1}"),
                text=t["text"].strip(),
                language=str(t.get("language", "")),
                location=str(t.get("location", "")),
                notes=str(t.get("notes", "")),
            )
        )
    for q in out:
        if q.id in seen:
            raise ValueError(f"question id {q.id!r} is used twice")
        seen.add(q.id)
    return out


@dataclass
class MatrixRow:
    date: str
    engine: str
    query: str
    mode: str = "chat"
    language: str = ""
    location: str = ""
    named: bool = False
    position: int | None = None
    described: str = ""
    accurate: str = "unknown"
    competitors: list[str] = field(default_factory=list)
    cited_urls: list[str] = field(default_factory=list)
    source: str = "manual"

    def __post_init__(self) -> None:
        if self.accurate not in ACCURACY:
            raise ValueError(f"accurate must be one of {', '.join(ACCURACY)}, not {self.accurate!r}")
        date.fromisoformat(self.date)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MatrixRow:
        names = set(cls.__dataclass_fields__)
        known = {k: v for k, v in data.items() if k in names}
        for key in ("date", "engine", "query"):
            if key not in known:
                raise ValueError(f"row is missing {key!r}")
        position = known.get("position")
        known["position"] = int(position) if position is not None else None
        known["named"] = bool(known.get("named", False))
        known["competitors"] = [str(c) for c in known.get("competitors") or []]
        known["cited_urls"] = [str(u) for u in known.get("cited_urls") or []]
        return cls(**known)


def append_rows(path: str | Path, rows: Iterable[MatrixRow]) -> int:
    """Append rows to a JSON Lines log (created when missing). Returns how many were written."""
    lines = [json.dumps(r.to_dict(), ensure_ascii=False) for r in rows]
    if not lines:
        return 0
    p = Path(path)
    prefix = ""
    if p.is_file() and p.stat().st_size:
        with p.open("rb") as fh:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b"\n":
                prefix = "\n"
    with p.open("a", encoding="utf-8") as fh:
        fh.write(prefix + "\n".join(lines) + "\n")
    return len(lines)


def read_rows(path: str | Path) -> list[MatrixRow]:
    """Read a JSON Lines log. A bad line raises ``ValueError`` naming its line number."""
    rows: list[MatrixRow] = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            rows.append(MatrixRow.from_dict(data))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{path}:{n}: {exc}") from exc
    return rows


# ---------------------------------------------------------------------------- reading an answer

_MD_LINK = re.compile(r"\]\(\s*<?(https?://(?:[^()\s<>]|\([^()\s]*\))+)>?(?:\s+\"[^\"]*\")?\s*\)")
_AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
_BARE = re.compile(r"https?://[^\s<>\[\]\"'`]+")
_TRAILING = ".,;:!?*_'\""

Competitors = Sequence[str] | Mapping[str, Sequence[str]]


def extract_urls(text: str) -> list[str]:
    """URLs in order of first appearance: markdown links, ``<autolinks>``, bare URLs, footnote lines."""
    found: list[tuple[int, str]] = []
    for rx in (_MD_LINK, _AUTOLINK):
        found += [(m.start(1), m.group(1)) for m in rx.finditer(text)]
    for m in _BARE.finditer(text):
        found.append((m.start(), _trim_url(m.group())))
    seen: set[str] = set()
    out: list[str] = []
    for _, url in sorted(found, key=lambda x: x[0]):
        url = _trim_url(url)
        if url not in seen and urlsplit(url).hostname:
            seen.add(url)
            out.append(url)
    return out


def _trim_url(url: str) -> str:
    while url and (url[-1] in _TRAILING or (url[-1] == ")" and url.count("(") < url.count(")"))):
        url = url[:-1]
    return url


def _blank_urls(text: str) -> str:
    def blank(m: re.Match[str]) -> str:
        return " " * len(m.group())

    for rx in (_MD_LINK, _AUTOLINK, _BARE):
        text = rx.sub(lambda m: "](" + blank(m)[2:] if m.group().startswith("](") else blank(m), text)
    return text


def _first_mention(text: str, names: Iterable[str]) -> int | None:
    best: int | None = None
    for name in names:
        name = name.strip()
        if not name:
            continue
        m = re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.IGNORECASE)
        if m and (best is None or m.start() < best):
            best = m.start()
    return best


def host_matches(url: str, domains: Iterable[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    if not host:  # a bare domain like "example.com/guide"
        host = url.split("/")[0].lower().removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in _domains(domains))


def _domains(domains: Iterable[str]) -> list[str]:
    out = []
    for d in domains:
        d = d.strip().lower()
        if "://" in d:
            d = urlsplit(d).hostname or ""
        d = d.removeprefix("www.").strip("/")
        if d:
            out.append(d)
    return out


def record_from_text(
    answer_text: str,
    *,
    brand_aliases: Sequence[str],
    competitors: Competitors = (),
    own_domains: Sequence[str] = (),
    engine: str = "",
    query: str = "",
    mode: str = "chat",
    language: str = "",
    location: str = "",
    day: date | None = None,
    accurate: str = "unknown",
    source: str = "manual",
) -> MatrixRow:
    """Turn an answer a person pasted (or an API returned) into a row.

    ``named`` is true when any brand alias appears as a whole word (case-insensitive, URLs ignored).
    ``position`` is the brand's place in the order of first mention among the brand and the competitors.
    ``cited_urls`` lists every URL in the answer, plus bare mentions of the brand's own domains.
    """
    plain = _blank_urls(answer_text)
    comp_names: dict[str, list[str]]
    if isinstance(competitors, Mapping):
        comp_names = {str(k): [str(k), *[str(a) for a in v]] for k, v in competitors.items()}
    else:
        comp_names = {c: [c] for c in competitors}
    brand_lower = {a.strip().lower() for a in brand_aliases if a.strip()}
    comp_names = {k: v for k, v in comp_names.items() if k.strip() and k.strip().lower() not in brand_lower}

    brand_at = _first_mention(plain, brand_aliases)
    comp_at = {
        name: at for name, aliases in comp_names.items() if (at := _first_mention(plain, aliases)) is not None
    }
    named = brand_at is not None
    position: int | None = None
    if brand_at is not None:
        position = 1 + sum(1 for at in comp_at.values() if at < brand_at)

    cited = extract_urls(answer_text)
    for d in _domains(own_domains):
        for m in re.finditer(rf"(?<![\w.@/-])(?:www\.)?{re.escape(d)}(?![\w-])(?:/[^\s)\]>]*)?", plain, re.I):
            literal = _trim_url(m.group())
            if literal not in cited:
                cited.append(literal)

    described = ""
    if brand_at is not None:
        for s, e in split_sentences(plain):
            if s <= brand_at < e:
                described = _flatten(answer_text[s:e])
                break
    return MatrixRow(
        date=(day or date.today()).isoformat(),
        engine=engine,
        query=query,
        mode=mode,
        language=language,
        location=location,
        named=named,
        position=position,
        described=described[:300],
        accurate=accurate,
        competitors=sorted(comp_at, key=lambda n: comp_at[n]),
        cited_urls=cited,
        source=source,
    )


def _flatten(text: str) -> str:
    text = _MD_LINK.sub("", text).replace("[", "").replace("]", "")
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"\(\s*\)", "", text)
    return " ".join(text.split())


# ---------------------------------------------------------------------------- summary


@dataclass
class EngineMonth:
    engine: str
    month: str
    asked: int = 0
    named: int = 0
    cited: int | None = None
    accurate: dict[str, int] = field(default_factory=lambda: dict.fromkeys(ACCURACY, 0))
    competitors: list[tuple[str, int]] = field(default_factory=list)

    @property
    def named_rate(self) -> float:
        return self.named / self.asked if self.asked else 0.0

    @property
    def cited_rate(self) -> float | None:
        if self.cited is None:
            return None
        return self.cited / self.asked if self.asked else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "month": self.month,
            "asked": self.asked,
            "named": self.named,
            "named_rate": round(self.named_rate, 4),
            "cited": self.cited,
            "cited_rate": None if self.cited_rate is None else round(self.cited_rate, 4),
            "accurate": self.accurate,
            "competitors": [{"name": n, "count": c} for n, c in self.competitors],
        }


def summary(rows: Iterable[MatrixRow], *, own_domains: Sequence[str] = (), top: int = 3) -> list[EngineMonth]:
    """Counts and rates per engine and month, newest month first. ``cited`` needs ``own_domains``."""
    groups: dict[tuple[str, str], list[MatrixRow]] = {}
    for r in rows:
        groups.setdefault((r.engine or "unknown", r.date[:7]), []).append(r)
    domains = _domains(own_domains)
    out: list[EngineMonth] = []
    for (engine, month), group in groups.items():
        stat = EngineMonth(engine=engine, month=month, asked=len(group))
        stat.named = sum(1 for r in group if r.named)
        if domains:
            stat.cited = sum(1 for r in group if any(host_matches(u, domains) for u in r.cited_urls))
        for r in group:
            stat.accurate[r.accurate] = stat.accurate.get(r.accurate, 0) + 1
        counter: Counter[str] = Counter(c for r in group for c in dict.fromkeys(r.competitors))
        stat.competitors = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
        out.append(stat)
    out.sort(key=lambda s: s.engine)
    out.sort(key=lambda s: s.month, reverse=True)
    return out


def summary_markdown(stats: Sequence[EngineMonth]) -> str:
    if not stats:
        return "No answers recorded yet.\n"
    lines = [
        "| Month | Engine | Asked | Named | Named rate | Cited | Cited rate "
        "| Accurate (yes/partly/no/unknown) | Competitors most named |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in stats:
        cited = "n/a" if s.cited is None else str(s.cited)
        rate = "n/a" if s.cited_rate is None else _pct(s.cited_rate)
        acc = "/".join(str(s.accurate.get(k, 0)) for k in ("yes", "partly", "no", "unknown"))
        comps = ", ".join(f"{n} ({c})" for n, c in s.competitors) or "none"
        lines.append(
            f"| {s.month} | {s.engine} | {s.asked} | {s.named} | {_pct(s.named_rate)} | {cited} | {rate} "
            f"| {acc} | {comps} |"
        )
    return "\n".join(lines) + "\n"


def _pct(rate: float) -> str:
    return f"{rate * 100:.0f}%"


# ---------------------------------------------------------------------------- experimental: ask an API


@dataclass(frozen=True)
class Provider:
    """An OpenAI-compatible ``/chat/completions`` endpoint. The API key is read from ``api_key_env``."""

    base_url: str
    model: str
    api_key_env: str = ""
    name: str = ""
    timeout: float = 60.0


class ProviderError(RuntimeError):
    """The provider could not be asked (no key, HTTP error, quota, unexpected reply)."""


def ask(
    question: str,
    provider: Provider,
    *,
    client: httpx.Client | None = None,
    brand_aliases: Sequence[str] = (),
    competitors: Competitors = (),
    own_domains: Sequence[str] = (),
    engine: str = "",
    language: str = "",
    location: str = "",
    day: date | None = None,
    env: Mapping[str, str] | None = None,
) -> MatrixRow:
    """Experimental: ask one question through an API and record the reply with ``mode="api"``.

    An API answer is not the same as what a person sees in the product (no personalisation, often no live
    search), so keep API rows apart from manual ones when you compare.
    """
    if not provider.base_url or not provider.model:
        raise ProviderError("set a provider base_url and model")
    environ = os.environ if env is None else env
    headers = {"Content-Type": "application/json"}
    if provider.api_key_env:
        key = environ.get(provider.api_key_env, "")
        if not key:
            raise ProviderError(f"environment variable {provider.api_key_env} is not set")
        headers["Authorization"] = f"Bearer {key}"
    payload = {"model": provider.model, "messages": [{"role": "user", "content": question}]}
    url = provider.base_url.rstrip("/") + "/chat/completions"
    own = client is None
    http = client or httpx.Client(timeout=provider.timeout)
    try:
        response = http.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise ProviderError(f"could not reach the provider: {type(exc).__name__}") from exc
    finally:
        if own:
            http.close()
    if response.status_code == 429:
        raise ProviderError("the provider says too many requests or quota reached (HTTP 429)")
    if response.status_code >= 400:
        raise ProviderError(f"the provider answered HTTP {response.status_code}")
    try:
        data = response.json()
        message = data["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderError("unexpected reply from the provider") from exc
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "\n".join(str(p.get("text", "")) for p in content if isinstance(p, Mapping))
    extra: list[str] = [u for u in data.get("citations") or [] if isinstance(u, str)]
    for note in message.get("annotations") or []:
        if isinstance(note, Mapping):
            cite = note.get("url_citation")
            if isinstance(cite, Mapping) and isinstance(cite.get("url"), str):
                extra.append(cite["url"])
    row = record_from_text(
        str(content),
        brand_aliases=brand_aliases,
        competitors=competitors,
        own_domains=own_domains,
        engine=engine or provider.name or provider.model,
        query=question,
        mode="api",
        language=language,
        location=location,
        day=day,
        source=f"api:{provider.name or provider.model}",
    )
    for u in extra:
        if u not in row.cited_urls:
            row.cited_urls.append(u)
    return row
