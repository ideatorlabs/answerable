from __future__ import annotations

from typing import Any

import pytest

from answerable.page import parse_html
from answerable.schema import RULES, check_json_ld, check_schema, iter_nodes, node_types

ARTICLE: dict[str, Any] = {
    "@context": "https://schema.org",
    "@type": "Article",
    "headline": "How lastmod works",
    "datePublished": "2026-10-01T09:00:00Z",
    "dateModified": "2026-10-02",
    "author": {"@type": "Person", "name": "Sam"},
    "publisher": {"@type": "Organization", "name": "Example Co"},
    "image": "https://www.example.com/i.png",
}


def rules(json_ld: Any, text: str = "") -> list[str]:
    return sorted(f.rule for f in check_json_ld(json_ld if isinstance(json_ld, list) else [json_ld], text))


def test_iter_nodes_and_types() -> None:
    data = [
        {
            "@context": "https://schema.org",
            "@graph": [{"@type": "WebSite"}, [{"@type": "schema:Organization"}]],
        },
        {"@type": ["https://schema.org/Article", "http://schema.org/BlogPosting"], "@graph": []},
        "not a node",
    ]
    nodes = list(iter_nodes(data))
    assert [node_types(n) for n in nodes] == [["WebSite"], ["Organization"], ["Article", "BlogPosting"]]
    assert node_types({"@type": 3}) == []


def test_complete_article_is_clean() -> None:
    assert rules(ARTICLE) == []
    assert rules({**ARTICLE, "@type": ["BlogPosting", "Thing"]}) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"headline": ""}, ["schema.article-missing"]),
        ({"author": None, "datePublished": None, "dateModified": None}, ["schema.article-missing"]),
        ({"publisher": None}, ["schema.article-recommended"]),
        ({"image": []}, ["schema.article-recommended"]),
        ({"dateModified": "2026-09-30"}, ["schema.article-dates"]),
        ({"dateModified": "2026-10-01T08:00:00Z"}, ["schema.article-dates"]),
        ({"dateModified": "2026-10-01"}, []),  # same day, date-only: not earlier
        ({"dateModified": "2026-10-01T10:00:00"}, []),  # naive timestamp read as UTC
        ({"datePublished": "1st October"}, ["schema.article-dates"]),
        ({"datePublished": "2026-02-30"}, ["schema.article-dates"]),
    ],
)
def test_article_rules(changes: dict[str, Any], expected: list[str]) -> None:
    node = {k: v for k, v in {**ARTICLE, **changes}.items() if v is not None}
    assert rules(node) == expected


def test_organization_and_website() -> None:
    org = {"@type": "Organization", "name": "Example Co", "url": "https://www.example.com/"}
    assert rules(org) == ["schema.organization-recommended"]
    full = {**org, "logo": "https://www.example.com/l.png", "sameAs": ["https://social.example.org/x"]}
    assert rules(full) == []
    assert rules({"@type": "LocalBusiness", "name": "Sample Store"}) == [
        "schema.organization-missing",
        "schema.organization-recommended",
    ]
    assert rules({"@type": "WebSite", "name": "Example Co", "url": "https://www.example.com/"}) == []
    assert rules({"@type": "WebSite", "name": "Example Co"}) == ["schema.website-missing"]


def test_breadcrumbs() -> None:
    good = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://www.example.com/"},
            {
                "@type": "ListItem",
                "position": "2",
                "item": {"@id": "https://www.example.com/g/", "name": "Guides"},
            },
            {"@type": "ListItem", "position": 3, "name": "This page"},  # the last item may omit item
        ],
    }
    assert rules(good) == []
    bad = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home"},
            {"@type": "ListItem", "position": 3, "item": "https://www.example.com/x"},
            {"@type": "ListItem", "position": "x", "name": "Last"},
        ],
    }
    messages = [f.message for f in check_json_ld([bad])]
    assert messages == [
        "Breadcrumb positions are not 1, 2, 3... in order.",
        "Breadcrumb item 1 has no item URL.",
        "Breadcrumb item 2 has no name.",
    ]
    assert rules({"@type": "BreadcrumbList"}) == ["schema.breadcrumb"]


def test_faq() -> None:
    faq = {
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "Do you ship abroad?", "acceptedAnswer": {"text": "Yes."}},
            {"@type": "Question", "name": "Can I return an item?"},
            "stray",
        ],
    }
    text = "Questions. Do you  ship abroad? Yes, to most countries."
    findings = check_json_ld([faq], text)
    assert sorted(f.rule for f in findings) == ["schema.faq-no-rich-result", "schema.faq-not-visible"]
    info = next(f for f in findings if f.rule == "schema.faq-no-rich-result")
    assert info.severity == "info" and "2026-05-07" in info.message
    assert info.source == "https://developers.google.com/search/updates"
    hidden = next(f for f in findings if f.rule == "schema.faq-not-visible")
    assert hidden.severity == "warning" and hidden.evidence == "Can I return an item?"


def test_products_and_offers() -> None:
    assert rules({"@type": "Product", "name": "Mug"}) == []  # offers are optional
    assert (
        rules({"@type": "Product", "name": "Mug", "offers": {"price": "12.00", "priceCurrency": "USD"}}) == []
    )
    assert rules({"@type": "Product", "name": "Mug", "offers": [{"priceCurrency": "USD"}, "x"]}) == [
        "schema.offer-price"
    ]
    assert rules({"@type": "Product", "offers": {"@type": "AggregateOffer", "lowPrice": 5}}) == [
        "schema.product-name"
    ]
    app = check_json_ld([{"@type": "SoftwareApplication", "offers": {"price": 0}}])
    assert [f.rule for f in app] == ["schema.product-name"]
    assert app[0].source.endswith("/structured-data/software-app")


def test_ratings_must_be_visible() -> None:
    product = {
        "@type": "Product",
        "name": "Mug",
        "aggregateRating": {"@type": "AggregateRating", "ratingValue": 4.8, "reviewCount": 31},
        "review": [{"@type": "Review", "reviewRating": {"@type": "Rating", "ratingValue": "5"}}],
    }
    findings = check_json_ld([product], "Rated 4.8 out of 5 by 31 people.")
    assert findings == []
    findings = check_json_ld([product], "Rated 14.85 by people.")
    assert [f.evidence for f in findings] == ["AggregateRating ratingValue 4.8", "Rating ratingValue 5"]
    assert {f.rule for f in findings} == {"schema.rating-not-visible"}


def test_check_schema_reads_page_facts() -> None:
    page = parse_html(
        '<script type="application/ld+json">{"@type": "FAQPage", "mainEntity": '
        '[{"@type": "Question", "name": "Is it free?"}]}</script><h2>Is it free?</h2><p>Yes.</p>',
        "https://a.example/faq",
    )
    findings = check_schema(page)
    assert [f.rule for f in findings] == ["schema.faq-no-rich-result"]
    assert findings[0].url == "https://a.example/faq"


def test_rules_table() -> None:
    for severity, source, checked in RULES.values():
        assert (
            severity in ("error", "warning", "info")
            and source.startswith("https://")
            and checked == "2026-12-04"
        )
