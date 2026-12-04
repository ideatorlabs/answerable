"""Load ``answerable.toml``: one small file that tells the routines who you are and how you work.

Every section is optional and every key has a default, so a missing file is fine. Keys Answerable does not
know are reported in ``Config.warnings`` (a typo should not be silently ignored).
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .cadence import DEFAULT_MONTHLY, DEFAULT_QUARTERLY, DEFAULT_WEEKDAYS, DayFocus

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised on 3.10 only
    import tomli as tomllib

DEFAULT_CONFIG = "answerable.toml"

DEFAULT_BANNED_PHRASES: tuple[str, ...] = (
    "game-changer",
    "game changer",
    "revolutionary",
    "revolutionize",
    "revolutionise",
    "unlock",
    "seamless",
    "seamlessly",
    "cutting-edge",
    "in today's fast-paced",
    "in today's digital age",
    "delve",
    "supercharge",
    "unleash",
    "world-class",
    "best-in-class",
    "next-level",
    "skyrocket",
)


@dataclass
class SiteConfig:
    url: str = ""
    name: str = ""
    aliases: list[str] = field(default_factory=list)
    competitors: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)

    @property
    def brand_names(self) -> list[str]:
        """The site name plus its aliases, without duplicates (case-insensitive)."""
        return _dedupe([self.name, *self.aliases])

    @property
    def own_domains(self) -> list[str]:
        """Hosts that count as "our site" when an answer cites a URL."""
        hosts = list(self.domains)
        if self.url:
            host = (urlsplit(self.url).hostname or "").lower()
            if host:
                hosts.append(host.removeprefix("www."))
        return _dedupe([h.lower().removeprefix("www.") for h in hosts])


@dataclass
class ContentConfig:
    banned_phrases: list[str] = field(default_factory=lambda: list(DEFAULT_BANNED_PHRASES))
    max_paragraph_sentences: int = 5
    answer_first_words: int = 60
    stale_after_days: int = 30


@dataclass
class ProviderConfig:
    """An OpenAI-compatible chat completions endpoint for the experimental ``matrix ask``."""

    name: str = ""
    base_url: str = ""
    model: str = ""
    api_key_env: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)


@dataclass
class MatrixConfig:
    questions: str = "questions.toml"
    engines: list[str] = field(default_factory=list)
    log: str = "matrix.jsonl"
    provider: ProviderConfig = field(default_factory=ProviderConfig)


@dataclass
class CadenceConfig:
    weekdays: dict[str, DayFocus] = field(default_factory=dict)
    monthly: list[str] = field(default_factory=list)
    quarterly: list[str] = field(default_factory=list)
    log: str = "DONE.md"
    max_age_days: int = 30

    def __post_init__(self) -> None:
        merged = {day: DayFocus(f.focus, list(f.checks)) for day, f in DEFAULT_WEEKDAYS.items()}
        merged.update(self.weekdays)
        self.weekdays = merged
        if not self.monthly:
            self.monthly = list(DEFAULT_MONTHLY)
        if not self.quarterly:
            self.quarterly = list(DEFAULT_QUARTERLY)


@dataclass
class IndexNowConfig:
    key: str = ""
    endpoint: str = "https://api.indexnow.org/indexnow"
    key_location: str = ""


@dataclass
class Config:
    site: SiteConfig = field(default_factory=SiteConfig)
    content: ContentConfig = field(default_factory=ContentConfig)
    matrix: MatrixConfig = field(default_factory=MatrixConfig)
    cadence: CadenceConfig = field(default_factory=CadenceConfig)
    indexnow: IndexNowConfig = field(default_factory=IndexNowConfig)
    path: str = ""
    warnings: list[str] = field(default_factory=list)


_KNOWN: dict[str, set[str]] = {
    "site": {"url", "name", "aliases", "competitors", "domains"},
    "content": {"banned_phrases", "max_paragraph_sentences", "answer_first_words", "stale_after_days"},
    "matrix": {"questions", "engines", "log", "provider"},
    "matrix.provider": {"name", "base_url", "model", "api_key_env"},
    "cadence": {"weekdays", "monthly", "quarterly", "log", "max_age_days"},
    "indexnow": {"key", "endpoint", "key_location"},
}


def load_config(path: str | Path | None = None) -> Config:
    """Read a config file. With no path, ``./answerable.toml`` is used when it exists, else defaults.

    An explicit path that does not exist raises ``FileNotFoundError``.
    """
    if path is None:
        default = Path(DEFAULT_CONFIG)
        if not default.is_file():
            return Config()
        path = default
    p = Path(path)
    with p.open("rb") as fh:
        data = tomllib.load(fh)
    config = parse_config(data)
    config.path = str(p)
    return config


def parse_config(data: Mapping[str, Any]) -> Config:
    """Build a ``Config`` from already-parsed TOML data."""
    warnings: list[str] = []
    for key in data:
        if key not in {"site", "content", "matrix", "cadence", "indexnow"}:
            warnings.append(f"unknown section [{key}] ignored")

    site_d = _section(data, "site", warnings)
    content_d = _section(data, "content", warnings)
    matrix_d = _section(data, "matrix", warnings)
    provider_d = _section(matrix_d, "provider", warnings, prefix="matrix.")
    cadence_d = _section(data, "cadence", warnings)
    indexnow_d = _section(data, "indexnow", warnings)

    site = SiteConfig(
        url=_str(site_d, "url", "site", warnings),
        name=_str(site_d, "name", "site", warnings),
        aliases=_strs(site_d, "aliases", "site", warnings),
        competitors=_strs(site_d, "competitors", "site", warnings),
        domains=_strs(site_d, "domains", "site", warnings),
    )
    content = ContentConfig()
    if "banned_phrases" in content_d:
        content.banned_phrases = _strs(content_d, "banned_phrases", "content", warnings)
    content.max_paragraph_sentences = _int(content_d, "max_paragraph_sentences", 5, "content", warnings)
    content.answer_first_words = _int(content_d, "answer_first_words", 60, "content", warnings)
    content.stale_after_days = _int(content_d, "stale_after_days", 30, "content", warnings)

    provider = ProviderConfig(
        name=_str(provider_d, "name", "matrix.provider", warnings),
        base_url=_str(provider_d, "base_url", "matrix.provider", warnings),
        model=_str(provider_d, "model", "matrix.provider", warnings),
        api_key_env=_str(provider_d, "api_key_env", "matrix.provider", warnings),
    )
    matrix = MatrixConfig(
        questions=_str(matrix_d, "questions", "matrix", warnings) or "questions.toml",
        engines=_strs(matrix_d, "engines", "matrix", warnings),
        log=_str(matrix_d, "log", "matrix", warnings) or "matrix.jsonl",
        provider=provider,
    )

    weekdays: dict[str, DayFocus] = {}
    week_d = _section(cadence_d, "weekdays", warnings, prefix="cadence.")
    for day, value in week_d.items():
        key = day.lower()[:3]
        if key not in DEFAULT_WEEKDAYS:
            warnings.append(f"unknown weekday [cadence.weekdays] {day} ignored")
            continue
        if isinstance(value, str):
            weekdays[key] = DayFocus(value)
        elif isinstance(value, Mapping):
            extra = set(value) - {"focus", "checks"}
            warnings.extend(f"unknown key cadence.weekdays.{day}.{k} ignored" for k in sorted(extra))
            weekdays[key] = DayFocus(
                str(value.get("focus", "")),
                [str(c) for c in value.get("checks", []) if isinstance(c, str)],
            )
        else:
            warnings.append(f"cadence.weekdays.{day} should be a string or a table")
    cadence = CadenceConfig(
        weekdays=weekdays,
        monthly=_strs(cadence_d, "monthly", "cadence", warnings),
        quarterly=_strs(cadence_d, "quarterly", "cadence", warnings),
        log=_str(cadence_d, "log", "cadence", warnings) or "DONE.md",
        max_age_days=_int(cadence_d, "max_age_days", 30, "cadence", warnings),
    )
    indexnow = IndexNowConfig(
        key=_str(indexnow_d, "key", "indexnow", warnings),
        endpoint=_str(indexnow_d, "endpoint", "indexnow", warnings) or IndexNowConfig.endpoint,
        key_location=_str(indexnow_d, "key_location", "indexnow", warnings),
    )
    return Config(
        site=site, content=content, matrix=matrix, cadence=cadence, indexnow=indexnow, warnings=warnings
    )


def _section(data: Mapping[str, Any], name: str, warnings: list[str], prefix: str = "") -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, Mapping):
        warnings.append(f"[{prefix}{name}] should be a table; ignored")
        return {}
    known = _KNOWN.get(prefix + name)
    if known is not None:
        warnings.extend(f"unknown key {prefix}{name}.{k} ignored" for k in sorted(set(value) - known))
    return dict(value)


def _str(d: Mapping[str, Any], key: str, where: str, warnings: list[str]) -> str:
    value = d.get(key, "")
    if not isinstance(value, str):
        warnings.append(f"{where}.{key} should be a string; ignored")
        return ""
    return value.strip()


def _strs(d: Mapping[str, Any], key: str, where: str, warnings: list[str]) -> list[str]:
    value = d.get(key, [])
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        warnings.append(f"{where}.{key} should be a list of strings; ignored")
        return []
    return [v.strip() for v in value if v.strip()]


def _int(d: Mapping[str, Any], key: str, default: int, where: str, warnings: list[str]) -> int:
    value = d.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        warnings.append(f"{where}.{key} should be a positive whole number; using {default}")
        return default
    return value


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        item = item.strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out
