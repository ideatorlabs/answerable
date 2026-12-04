"""JSON-LD checks: does the structured data say what the page says, with the properties readers use?

Works on ``PageFacts.json_ld`` (already-parsed blocks). Handles ``@graph``, top-level arrays, ``@type`` lists
and prefixed types (``schema:Article``, ``https://schema.org/Article``). Only top-level and ``@graph`` nodes
are checked by type; ratings are looked for at any depth, because they usually sit inside a Product.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any

from ._rules import CHECKED, RuleTable, make_finding
from .findings import Finding

if TYPE_CHECKING:
    from .page import PageFacts

G = "https://developers.google.com/search/docs/appearance"
POLICIES = f"{G}/structured-data/sd-policies"
RULES: RuleTable = {
    "schema.organization-missing": ("warning", f"{G}/structured-data/organization", CHECKED),
    "schema.organization-recommended": ("info", f"{G}/structured-data/organization", CHECKED),
    "schema.website-missing": ("warning", f"{G}/site-names", CHECKED),
    "schema.article-missing": ("warning", f"{G}/structured-data/article", CHECKED),
    "schema.article-recommended": ("info", f"{G}/structured-data/article", CHECKED),
    "schema.article-dates": ("warning", f"{G}/structured-data/article", CHECKED),
    "schema.breadcrumb": ("warning", f"{G}/structured-data/breadcrumb", CHECKED),
    "schema.faq-no-rich-result": ("info", "https://developers.google.com/search/updates", CHECKED),
    "schema.faq-not-visible": ("warning", POLICIES, CHECKED),
    "schema.product-name": ("warning", f"{G}/structured-data/product", CHECKED),
    "schema.offer-price": ("warning", f"{G}/structured-data/product", CHECKED),
    "schema.rating-not-visible": ("warning", POLICIES, CHECKED),
}

ARTICLE = frozenset({"Article", "BlogPosting", "NewsArticle", "TechArticle", "Report", "ScholarlyArticle"})
_Add = Callable[..., None]
PRODUCT_SOURCES = {
    "Product": f"{G}/structured-data/product",
    "SoftwareApplication": f"{G}/structured-data/software-app",
    "MobileApplication": f"{G}/structured-data/software-app",
    "WebApplication": f"{G}/structured-data/software-app",
}


def iter_nodes(json_ld: Any) -> Iterator[dict[str, Any]]:
    """Top-level nodes: each dict, each item of an array, each node in an ``@graph``."""
    if isinstance(json_ld, list):
        for item in json_ld:
            yield from iter_nodes(item)
    elif isinstance(json_ld, dict):
        if "@graph" in json_ld:
            if "@type" in json_ld:
                yield json_ld
            yield from iter_nodes(json_ld["@graph"])
        else:
            yield json_ld


def node_types(node: dict[str, Any]) -> list[str]:
    """``@type`` as a list of bare names (``https://schema.org/Article`` -> ``Article``)."""
    raw = node.get("@type", [])
    values = raw if isinstance(raw, list) else [raw]
    return [re.split(r"[/:#]", v)[-1] for v in values if isinstance(v, str) and v]


def _walk(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _present(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return value is not None


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _plain(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(text.casefold().split())


def _parse_date(value: Any) -> tuple[datetime, bool] | None:
    """(moment, date_only) for an ISO 8601 string; None when it can't be read."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        if len(text) == 10:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc), True
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment, False


def _label(node: dict[str, Any]) -> str:
    types = "/".join(node_types(node)) or "untyped"
    name = node.get("name") or node.get("headline") or ""
    return f"{types} '{name}'" if isinstance(name, str) and name else types


def check_json_ld(json_ld: list[Any], visible_text: str = "", *, url: str = "") -> list[Finding]:
    """Findings for every JSON-LD node on one page. ``visible_text`` is what a reader sees."""
    out: list[Finding] = []
    seen_text = _plain(visible_text)

    def add(rule: str, message: str, evidence: str = "", fix: str = "", source: str = "") -> None:
        out.append(make_finding(RULES, rule, message, url=url, evidence=evidence, fix=fix, source=source))

    for node in iter_nodes(json_ld):
        types = set(node_types(node))
        if "Organization" in types or types & {"Corporation", "LocalBusiness", "OnlineStore", "NGO"}:
            _organization(node, add)
        if "WebSite" in types:
            missing = [k for k in ("name", "url") if not _present(node.get(k))]
            if missing:
                add(
                    "schema.website-missing",
                    f"WebSite markup has no {' or '.join(missing)}.",
                    _label(node),
                    "Give WebSite a name (the site name you want shown) and the home page url.",
                )
        if types & ARTICLE:
            _article(node, add)
        if "BreadcrumbList" in types:
            _breadcrumb(node, add)
        if "FAQPage" in types:
            _faq(node, seen_text, add)
        product_types = types & PRODUCT_SOURCES.keys()
        if product_types:
            _product(node, PRODUCT_SOURCES[sorted(product_types)[0]], add)

    for node in _walk(json_ld):
        if "ratingValue" not in node:
            continue
        value = node["ratingValue"]
        shown = str(value).strip()
        if shown and not re.search(rf"(?<![\d.]){re.escape(shown.casefold())}(?![\d])", seen_text):
            kind = "/".join(node_types(node)) or "rating"
            add(
                "schema.rating-not-visible",
                "The markup carries a rating that is not shown on the page; don't mark up ratings that "
                "aren't on the page.",
                f"{kind} ratingValue {shown}",
                "Show the rating (and its count) on the page, or remove it from the markup.",
            )
    return out


def check_schema(facts: PageFacts) -> list[Finding]:
    return check_json_ld(facts.json_ld, facts.visible_text, url=facts.url)


def _organization(node: dict[str, Any], add: _Add) -> None:
    missing = [k for k in ("name", "url") if not _present(node.get(k))]
    if missing:
        add(
            "schema.organization-missing",
            f"Organization markup has no {' or '.join(missing)}.",
            _label(node),
            "Add the organization's name and home page url.",
        )
    recommended = [k for k in ("logo", "sameAs") if not _present(node.get(k))]
    if recommended:
        add(
            "schema.organization-recommended",
            f"Organization markup has no {' or '.join(recommended)} (recommended).",
            _label(node),
            "Add a logo URL and sameAs links to the organization's official profiles.",
        )


def _article(node: dict[str, Any], add: _Add) -> None:
    label = _label(node)
    missing = [k for k in ("headline", "datePublished", "author") if not _present(node.get(k))]
    if missing:
        add(
            "schema.article-missing",
            f"Article markup has no {', '.join(missing)}.",
            label,
            "Add headline, datePublished and author so readers know what, when and who.",
        )
    recommended = [k for k in ("publisher", "image") if not _present(node.get(k))]
    if recommended:
        add(
            "schema.article-recommended",
            f"Article markup has no {' or '.join(recommended)} (recommended).",
            label,
            "Add the publisher and a representative image.",
        )
    published_raw, modified_raw = node.get("datePublished"), node.get("dateModified")
    published, modified = _parse_date(published_raw), _parse_date(modified_raw)
    for key, raw, parsed in (
        ("datePublished", published_raw, published),
        ("dateModified", modified_raw, modified),
    ):
        if _present(raw) and parsed is None:
            add(
                "schema.article-dates",
                f"{key} is not an ISO 8601 date.",
                f"{key}: {raw}",
                "Write dates as ISO 8601, for example 2026-01-31 or 2026-01-31T09:00:00+00:00.",
            )
    if published and modified:
        (p, p_day), (m, m_day) = published, modified
        earlier = m.date() < p.date() if (p_day or m_day) else m < p
        if earlier:
            add(
                "schema.article-dates",
                "dateModified is earlier than datePublished.",
                f"datePublished {published_raw}, dateModified {modified_raw}",
                "Set dateModified to the last real update, on or after datePublished.",
            )


def _breadcrumb(node: dict[str, Any], add: _Add) -> None:
    items = [i for i in _as_list(node.get("itemListElement")) if isinstance(i, dict)]
    if not items:
        add(
            "schema.breadcrumb",
            "BreadcrumbList has no itemListElement items.",
            _label(node),
            "List each breadcrumb as a ListItem with position, name and item.",
        )
        return
    positions = [i.get("position") for i in items]
    expected = list(range(1, len(items) + 1))
    as_ints = []
    for p in positions:
        try:
            as_ints.append(int(p))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            as_ints.append(-1)
    if as_ints != expected:
        add(
            "schema.breadcrumb",
            "Breadcrumb positions are not 1, 2, 3... in order.",
            f"positions {positions}",
            "Number the ListItems from 1 without gaps.",
        )
    for index, item in enumerate(items):
        target = item.get("item")
        name = item.get("name") or (target.get("name") if isinstance(target, dict) else None)
        last = index == len(items) - 1
        if not _present(name):
            add(
                "schema.breadcrumb",
                f"Breadcrumb item {index + 1} has no name.",
                str(item)[:160],
                "Give every breadcrumb a name.",
            )
        if not _present(target) and not last:
            add(
                "schema.breadcrumb",
                f"Breadcrumb item {index + 1} has no item URL.",
                str(item)[:160],
                "Give every breadcrumb except the last an item URL.",
            )


def _faq(node: dict[str, Any], seen_text: str, add: _Add) -> None:
    add(
        "schema.faq-no-rich-result",
        "FAQPage markup is valid schema.org, but Google no longer shows FAQ rich results (since 2026-05-07).",
        _label(node),
        "Keep it only if other readers use it; don't expect a Google rich result.",
    )
    for question in _as_list(node.get("mainEntity")):
        if not isinstance(question, dict):
            continue
        text = question.get("name")
        if isinstance(text, str) and text.strip() and _plain(text) not in seen_text:
            add(
                "schema.faq-not-visible",
                "An FAQ question in the markup is not visible on the page.",
                text.strip()[:160],
                "Show every marked-up question and answer on the page, or remove it from the markup.",
            )


def _product(node: dict[str, Any], source: str, add: _Add) -> None:
    if not _present(node.get("name")):
        add(
            "schema.product-name",
            f"{'/'.join(node_types(node))} markup has no name.",
            _label(node),
            "Add the product or application name.",
            source,
        )
    for offer in _as_list(node.get("offers")):
        if not isinstance(offer, dict):
            continue
        has_price = any(_present(offer.get(k)) for k in ("price", "lowPrice", "priceSpecification"))
        if not has_price:
            add(
                "schema.offer-price",
                "An offer in the markup has no price.",
                str(offer)[:160],
                "Add price and priceCurrency to the offer, or remove the offer.",
                source,
            )
