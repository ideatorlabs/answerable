"""Lint Markdown or HTML drafts before they ship.

The checks are house practice for pages meant to be quoted by search and AI answers: lead with the answer,
put a source next to every statistic, date your sources, keep paragraphs short, skip the hype words. Each
finding points at a line (``draft.md:12``) and quotes what it saw.

The linter is tuned for few false positives: years, dates, version numbers, phone-like numbers and numbers
inside code or link targets are never treated as statistics.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from ._rules import CHECKED, METHOD_URL, RuleTable, make_finding
from .config import ContentConfig
from .findings import Finding, Report

DATES_DOC = "https://developers.google.com/search/docs/appearance/publication-dates"

RULES: RuleTable = {
    "content.answer-first": ("warning", METHOD_URL, CHECKED),
    "content.unsourced-number": ("warning", METHOD_URL, CHECKED),
    "content.no-sources": ("warning", METHOD_URL, CHECKED),
    "content.stale-source": ("info", METHOD_URL, CHECKED),
    "content.banned-phrase": ("warning", METHOD_URL, CHECKED),
    "content.long-paragraph": ("info", METHOD_URL, CHECKED),
    "content.missing-dates": ("info", DATES_DOC, CHECKED),
    "content.heading-case": ("info", METHOD_URL, CHECKED),
}

# Names that are capitalised in any sentence-case heading; site names and competitors are added per run.
COMMON_NAMES: tuple[str, ...] = (
    "Google Search Console",
    "Search Console",
    "Google",
    "Bing",
    "ChatGPT",
    "OpenAI",
    "Perplexity",
    "Gemini",
    "Claude",
    "Copilot",
    "Microsoft",
    "Apple",
    "Python",
    "GitHub",
    "WordPress",
    "Markdown",
    "I",
)


# ---------------------------------------------------------------------------- document model


@dataclass
class Block:
    """A paragraph-level piece of a draft. ``text`` keeps links as ``[text](url)`` and code in backticks."""

    kind: str  # heading | paragraph | item | quote | table | code | footnote
    text: str
    line: int
    level: int = 0


@dataclass
class Draft:
    name: str
    blocks: list[Block] = field(default_factory=list)
    front: dict[str, str] = field(default_factory=dict)
    has_dates: bool = False


_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_ATX = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+(.*)$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_FOOTDEF = re.compile(r"^\s{0,3}\[\^[^\]]+\]:\s*(.*)$")
_LINKDEF = re.compile(r"^\s{0,3}\[[^\]^][^\]]*\]:\s*\S+")
_HR = re.compile(r"^\s{0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")
_DATE_KEYS = {
    "date",
    "published",
    "publishdate",
    "pubdate",
    "updated",
    "lastmod",
    "last_modified",
    "modified",
    "datepublished",
    "datemodified",
    "date_published",
    "date_modified",
}


def parse_markdown(text: str, name: str = "draft.md") -> Draft:
    lines = text.splitlines()
    draft = Draft(name=name)
    i = 0
    if lines and lines[0].strip() in ("---", "+++"):
        fence = lines[0].strip()
        for j in range(1, len(lines)):
            if lines[j].strip() == fence:
                for raw in lines[1:j]:
                    m = re.match(r"^\s*([A-Za-z_][\w-]*)\s*[:=]\s*(.*)$", raw)
                    if m:
                        draft.front[m.group(1).lower()] = m.group(2).strip().strip("\"'")
                i = j + 1
                break
    buf: list[str] = []
    kind = ""
    start = 0

    def flush() -> None:
        nonlocal buf, kind
        if buf:
            draft.blocks.append(Block(kind, "\n".join(buf).strip(), start))
        buf, kind = [], ""

    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        fence_m = _FENCE.match(line)
        if fence_m:
            flush()
            marker = fence_m.group(1)
            j = i + 1
            while j < n and not lines[j].strip().startswith(marker):
                j += 1
            draft.blocks.append(Block("code", "\n".join(lines[i + 1 : j]), i + 1))
            i = j + 1
            continue
        if stripped.startswith("<!--"):
            flush()
            while i < n and "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        if not stripped:
            flush()
            i += 1
            continue
        atx = _ATX.match(line)
        if atx:
            flush()
            draft.blocks.append(Block("heading", atx.group(2), i + 1, len(atx.group(1))))
            i += 1
            continue
        if kind == "paragraph" and buf and re.fullmatch(r"=+|-+", stripped):
            heading = " ".join(s.strip() for s in buf)
            draft.blocks.append(Block("heading", heading, start, 1 if stripped[0] == "=" else 2))
            buf, kind = [], ""
            i += 1
            continue
        if _HR.match(line):
            flush()
            i += 1
            continue
        foot = _FOOTDEF.match(line)
        if foot:
            flush()
            kind, start, buf = "footnote", i + 1, [foot.group(1)]
            i += 1
            continue
        if _LINKDEF.match(line):
            flush()
            i += 1
            continue
        item = _ITEM.match(line)
        if item:
            flush()
            kind, start, buf = "item", i + 1, [item.group(1)]
            i += 1
            continue
        quote = _QUOTE.match(line)
        if quote:
            if kind != "quote":
                flush()
                kind, start = "quote", i + 1
            buf.append(quote.group(1))
            i += 1
            continue
        if stripped.startswith("|"):
            flush()
            draft.blocks.append(Block("table", stripped, i + 1))
            i += 1
            continue
        if not buf:
            kind, start = "paragraph", i + 1
        buf.append(stripped)
        i += 1
    flush()
    draft.has_dates = bool(_DATE_KEYS & set(draft.front)) or _has_visible_date(draft.blocks)
    return draft


class _HTMLDraft(HTMLParser):
    BLOCKS = {
        "h1": "heading",
        "h2": "heading",
        "h3": "heading",
        "h4": "heading",
        "h5": "heading",
        "h6": "heading",
        "p": "paragraph",
        "li": "item",
        "blockquote": "quote",
        "td": "table",
        "th": "table",
        "dd": "paragraph",
        "dt": "paragraph",
        "figcaption": "paragraph",
    }
    BREAKS = {"div", "section", "article", "main", "header", "footer", "aside", "ul", "ol", "table", "tr"}
    SKIP = {"script", "style", "template", "noscript", "pre", "svg"}

    def __init__(self, name: str) -> None:
        super().__init__(convert_charrefs=True)
        self.draft = Draft(name=name)
        self.buf: list[str] = []
        self.kind = "paragraph"
        self.level = 0
        self.line = 0
        self.skip_depth = 0
        self.skip_tag = ""
        self.hrefs: list[str] = []
        self.title = ""
        self.in_title = False
        self.script_type = ""
        self.script_text: list[str] = []

    def _flush(self) -> None:
        text = "".join(self.buf)
        if text.strip():
            lead = text[: len(text) - len(text.lstrip())]
            self.draft.blocks.append(Block(self.kind, text.strip(), self.line + lead.count("\n"), self.level))
        self.buf = []
        self.kind, self.level, self.line = "paragraph", 0, 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        if tag in self.SKIP:
            self._flush()
            if tag == "pre":
                self.draft.blocks.append(Block("code", "", self.getpos()[0]))
            self.skip_tag, self.skip_depth = tag, 1
            self.script_type = a.get("type", "").lower() if tag == "script" else ""
            self.script_text = []
            return
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key in {
                "article:published_time",
                "article:modified_time",
                "date",
                "datepublished",
                "datemodified",
                "dcterms.date",
                "dcterms.modified",
                "last-modified",
            }:
                self.draft.has_dates = True
        elif tag == "time" and a.get("datetime"):
            self.draft.has_dates = True
        if tag in self.BLOCKS:
            self._flush()
            self.kind = self.BLOCKS[tag]
            self.level = int(tag[1]) if self.kind == "heading" else 0
            self.line = self.getpos()[0]
        elif tag in self.BREAKS:
            self._flush()
        elif tag == "a":
            self.hrefs.append(a.get("href", ""))
            self._text("[")
        elif tag == "code":
            self._text("`")
        elif tag == "br":
            self._text("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if not self.skip_depth and self.script_type == "application/ld+json":
                    blob = "".join(self.script_text)
                    if re.search(r'"date(Published|Modified)"\s*:', blob):
                        self.draft.has_dates = True
            return
        if tag == "title":
            self.in_title = False
        elif tag in self.BLOCKS or tag in self.BREAKS:
            self._flush()
        elif tag == "a":
            href = self.hrefs.pop() if self.hrefs else ""
            self._text(f"]({href or '#'})")
        elif tag == "code":
            self._text("`")

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            if self.skip_tag == "script":
                self.script_text.append(data)
            return
        if self.in_title:
            self.title += data
            return
        self._text(data)

    def _text(self, data: str) -> None:
        if not self.line and data.strip():
            self.line = self.getpos()[0]
        self.buf.append(data)


def parse_html(text: str, name: str = "draft.html") -> Draft:
    parser = _HTMLDraft(name)
    parser.feed(text)
    parser.close()
    parser._flush()
    draft = parser.draft
    if parser.title.strip() and not any(b.kind == "heading" and b.level == 1 for b in draft.blocks):
        draft.front["title"] = parser.title.strip()
    draft.has_dates = draft.has_dates or _has_visible_date(draft.blocks)
    return draft


def parse_draft(text: str, name: str = "draft.md", *, html: bool | None = None) -> Draft:
    """Parse as HTML when ``html`` is true, the name ends in .html/.htm, or the text starts with a tag."""
    if html is None:
        html = name.lower().endswith((".html", ".htm")) or bool(
            re.match(r"\s*<(!doctype|html|head|body|article|main|section|div|h1|p)\b", text, re.IGNORECASE)
        )
    return parse_html(text, name) if html else parse_markdown(text, name)


# ---------------------------------------------------------------------------- text helpers

_ABBREVIATION_WORDS = (
    "e.g i.e etc vs mr mrs ms dr st no approx inc ltd co fig cf al jr sr u.s u.k corp dept est p pp vol"
)
_ABBREVIATIONS = frozenset(_ABBREVIATION_WORDS.split())
_SENT_END = re.compile(r"[.!?]+[\"'”’)\]*_]*(?=\s|$)")


def split_sentences(text: str) -> list[tuple[int, int]]:
    """Sentence spans in ``text``. Decimals, versions, domains and common abbreviations do not split."""
    spans: list[tuple[int, int]] = []
    start = 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        if m.group().startswith("."):
            w = re.search(r"(\S+)$", text[start : m.start()])
            word = w.group(1).lower().lstrip("([\"'*_") if w else ""
            if word in _ABBREVIATIONS or re.fullmatch(r"[a-z]", word):
                continue
        rest = text[end:]
        nxt = rest.lstrip()
        if nxt and not re.match(r"[\"'“‘(\[*_]*[A-Z0-9]", nxt):
            continue
        if text[start:end].strip():
            spans.append((start, end))
        start = end + (len(rest) - len(nxt))
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


_INLINE_CODE = re.compile(r"`[^`]*`")
_LINK_TARGET = re.compile(r"\]\((?:[^()\s]|\([^()\s]*\))*(?:\s+\"[^\"]*\")?\)")
_AUTOLINK = re.compile(r"<(?:https?://|mailto:)[^>\s]+>")
_BARE_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>()\[\]]+")


def _plain(text: str) -> str:
    """Text for matching: inline code and URLs blanked out (same length, so offsets still line up)."""

    def blank(m: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", m.group())

    for pattern in (_INLINE_CODE, _AUTOLINK, _LINK_TARGET, _BARE_URL):
        text = pattern.sub(blank, text)
    return text


_SOURCE_MARK = re.compile(
    r"\]\([^)\s]+|\]\[[^\]]*\]|https?://|<https?://|\[\^[^\]]+\]|\[\d{1,3}\]|<sup\b|www\.\w", re.IGNORECASE
)
_NUM = r"\d(?:[\d,]*\d)?(?:\.\d+)?"
_STAT_PATTERNS = (
    re.compile(rf"(?<![\w.]){_NUM}\s?(?:%|percent\b|per cent\b|percentage points?\b)", re.IGNORECASE),
    re.compile(rf"[$€£₹¥]\s?{_NUM}"),
    re.compile(rf"\b(?:USD|EUR|GBP|INR|AUD|CAD|JPY|Rs\.?)\s?{_NUM}"),
    re.compile(
        rf"(?<![\w.]){_NUM}\s?(?:k|m|bn|million|billion|thousand|lakh|crore)?\s?"
        r"(?:USD|EUR|GBP|INR|dollars|euros|pounds|rupees)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:\d+(?:\.\d+)?|two|three|four|five|six|seven|eight|nine|ten)\s?(?:x|×|times|-fold|fold)\s+"
        r"(?:more|less|fewer|faster|slower|higher|lower|greater|larger|smaller|bigger|better|worse|"
        r"likelier|cheaper|longer|shorter|as|the)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b\d+(?:\.\d+)?[x×]\s+(?:increase|growth|return|roi|improvement|boost|lift|uplift)\b", re.I),
    re.compile(rf"(?<![\w.]){_NUM}\s+(?:in|out of)\s+every\s+{_NUM}\b", re.IGNORECASE),
    re.compile(rf"(?<![\w.]){_NUM}\s+out\s+of\s+{_NUM}\b", re.IGNORECASE),
    re.compile(
        r"(?<![\w.])\d+\s+in\s+\d+\s+(?:people|adults|users|customers|visitors|buyers|shoppers|businesses|"
        r"companies|respondents|households|children|teens|women|men|teams|sites|websites|pages|searches|"
        r"queries|marketers|owners|shops|stores)\b",
        re.IGNORECASE,
    ),
)
_SOURCES_HEADING = re.compile(
    r"^(?:sources?|references?|citations?|bibliography|further reading|notes and sources|data sources)\b",
    re.IGNORECASE,
)
_CHECKED = re.compile(r"\bchecked:?\s+(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)
_VISIBLE_DATE = re.compile(
    r"\b(?:published|updated|last updated|last reviewed|reviewed|posted)\b[^\n]{0,40}?"
    r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Z][a-z]+\.?\s+\d{4}|[A-Z][a-z]+\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4})",
    re.IGNORECASE,
)
_META_LINE = re.compile(
    r"^\s*(?:[*_]{0,2})(?:published|updated|last updated|by\s|written by|posted|reading time|\d+\s*min read)",
    re.IGNORECASE,
)
_SMALL_WORD_LIST = (
    "a an the and or but nor of to in on for with at by vs from as per via into onto over "
    "if is it be so up out off"
)
_SMALL_WORDS = frozenset(_SMALL_WORD_LIST.split())


def _has_visible_date(blocks: Iterable[Block]) -> bool:
    return any(b.kind != "code" and _VISIBLE_DATE.search(b.text) for b in blocks)


def _stat(text: str) -> re.Match[str] | None:
    plain = _plain(text)
    hits = [m for p in _STAT_PATTERNS if (m := p.search(plain))]
    return min(hits, key=lambda m: m.start()) if hits else None


def _words(text: str) -> int:
    return len(re.findall(r"[\w’'-]+", _plain(text).replace("[", " ").replace("]", " ")))


def _line_at(block: Block, offset: int) -> int:
    return block.line + block.text[:offset].count("\n")


def _short(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------------- the linter

_Adder = Callable[[str, str, int, str, str], None]


def lint_text(
    text: str,
    *,
    name: str = "draft.md",
    config: ContentConfig | None = None,
    today: date | None = None,
    known_names: Sequence[str] = (),
    html: bool | None = None,
) -> list[Finding]:
    """Lint one draft and return findings (``url`` is ``name:line``)."""
    cfg = config or ContentConfig()
    today = today or date.today()
    draft = parse_draft(text, name, html=html)
    out: list[Finding] = []

    def add(rule: str, message: str, line: int, evidence: str, fix: str) -> None:
        out.append(
            make_finding(RULES, rule, message, url=f"{name}:{line}", evidence=_short(evidence), fix=fix)
        )

    blocks = draft.blocks
    # which blocks sit under a Sources heading
    in_sources: list[bool] = []
    sources_level = 0
    for b in blocks:
        if b.kind == "heading":
            if sources_level and b.level <= sources_level:
                sources_level = 0
            if _SOURCES_HEADING.match(_plain(b.text).strip("[]*_ :")):
                sources_level = b.level or 2
                in_sources.append(False)
                continue
        in_sources.append(bool(sources_level) and b.kind != "heading")
    has_sources = any(in_sources) or any(b.kind == "footnote" for b in blocks)

    _answer_first(draft, cfg, add)

    # statistics need a source next to them
    first_stat: tuple[int, str] | None = None
    prose = {"paragraph", "item", "quote"}
    for idx, b in enumerate(blocks):
        if b.kind not in prose or in_sources[idx]:
            continue
        spans = split_sentences(b.text)
        for n, (s, e) in enumerate(spans):
            sentence = b.text[s:e]
            m = _stat(sentence)
            if not m:
                continue
            line = _line_at(b, s)
            if first_stat is None:
                first_stat = (line, sentence)
            nxt = b.text[spans[n + 1][0] : spans[n + 1][1]] if n + 1 < len(spans) else _next_text(blocks, idx)
            if _SOURCE_MARK.search(sentence) or _SOURCE_MARK.search(nxt):
                continue
            add(
                "content.unsourced-number",
                f"Number with no source next to it: {m.group().strip()!r}",
                line,
                sentence,
                "Link the source in this sentence or the next, or remove the number.",
            )

    if first_stat and not has_sources:
        add(
            "content.no-sources",
            "The draft cites numbers but has no Sources section",
            first_stat[0],
            first_stat[1],
            "Add a Sources section listing each source with 'checked YYYY-MM-DD'.",
        )
    for idx, b in enumerate(blocks):
        if not (in_sources[idx] or b.kind == "footnote") or b.kind in {"code", "heading"}:
            continue
        if not _SOURCE_MARK.search(b.text) and b.kind != "footnote" and not _CHECKED.search(b.text):
            continue  # free text under the heading, not a source line
        m = _CHECKED.search(b.text)
        if not m:
            add(
                "content.no-sources",
                "Source line has no 'checked YYYY-MM-DD' date",
                b.line,
                b.text,
                "Add 'checked YYYY-MM-DD' with the date you last read the source.",
            )
            continue
        try:
            when = date.fromisoformat(m.group(1))
        except ValueError:
            continue
        age = (today - when).days
        if age > cfg.stale_after_days:
            add(
                "content.stale-source",
                f"Source last checked {when} ({age} days ago, limit {cfg.stale_after_days})",
                b.line,
                b.text,
                "Re-read the source, confirm the number and update the checked date.",
            )

    # hype words
    patterns = [(p, _phrase_re(p)) for p in cfg.banned_phrases if p.strip()]
    for b in blocks:
        if b.kind == "code":
            continue
        plain = _plain(b.text).replace("’", "'")
        taken: list[tuple[int, int, str]] = []
        for phrase, rx in patterns:
            for m in rx.finditer(plain):
                # "game changer" after "game-changer", "seamlessly" after "seamless": one finding per spot
                if not any(m.start() < end and begin < m.end() for begin, end, _ in taken):
                    taken.append((m.start(), m.end(), phrase))
        for begin, _, phrase in sorted(taken):
            add(
                "content.banned-phrase",
                f"Avoid {phrase!r}",
                _line_at(b, begin),
                b.text.splitlines()[b.text[:begin].count("\n")],
                "Say what the thing does, in plain words.",
            )

    for b in blocks:
        if b.kind in {"paragraph", "quote"}:
            count = len(split_sentences(b.text))
            if count > cfg.max_paragraph_sentences:
                add(
                    "content.long-paragraph",
                    f"Paragraph has {count} sentences (limit {cfg.max_paragraph_sentences})",
                    b.line,
                    b.text,
                    "Split it, or turn the steps into a list.",
                )

    if not draft.has_dates:
        add(
            "content.missing-dates",
            "No published or updated date found",
            1,
            "",
            "Show a visible 'Published' or 'Updated' date, or set date/updated in front matter.",
        )

    names = sorted({*COMMON_NAMES, *known_names}, key=len, reverse=True)
    for b in blocks:
        if b.kind == "heading" and _title_case(b.text, names):
            add(
                "content.heading-case",
                "Heading is in Title Case; sentence case reads more naturally",
                b.line,
                b.text,
                "Capitalise only the first word and names.",
            )
    return out


def _next_text(blocks: list[Block], idx: int) -> str:
    if idx + 1 < len(blocks) and blocks[idx + 1].kind in {"paragraph", "item", "quote", "footnote"}:
        nb = blocks[idx + 1]
        spans = split_sentences(nb.text)
        return nb.text[spans[0][0] : spans[0][1]] if spans else ""
    return ""


def _answer_first(draft: Draft, cfg: ContentConfig, add: _Adder) -> None:
    blocks = draft.blocks
    start = 0
    title_line = 1
    for i, b in enumerate(blocks):
        if b.kind == "heading" and b.level == 1:
            start, title_line = i + 1, b.line
            break
    else:
        if not draft.front.get("title") and blocks and blocks[0].kind == "heading":
            start, title_line = 1, blocks[0].line
    for b in blocks[start:]:
        if b.kind == "code" or b.kind == "table":
            continue
        if b.kind in {"paragraph", "quote", "item"}:
            text = b.text.strip()
            if _META_LINE.match(text) or re.fullmatch(r"(?:!\[[^\]]*\]\([^)]*\)\s*)+", text):
                continue
            spans = split_sentences(text)[:3]
            opening = text[spans[0][0] : spans[-1][1]] if spans else text
            words = _words(opening)
            if words > cfg.answer_first_words:
                add(
                    "content.answer-first",
                    f"Opening runs {words} words (limit {cfg.answer_first_words})",
                    b.line,
                    opening,
                    "Answer the question in the first two or three short sentences, then explain.",
                )
            return
        break
    add(
        "content.answer-first",
        "No answer paragraph right after the title",
        title_line,
        "",
        "Start with two or three sentences that answer the title's question.",
    )


def _phrase_re(phrase: str) -> re.Pattern[str]:
    words = phrase.lower().replace("’", "'").split()
    body = r"[\s-]+".join(re.escape(w).replace(r"\-", r"[\s-]") for w in words)
    if len(words) == 1 and re.fullmatch(r"[a-z]+", words[0]):
        stem = words[0]
        alts = [re.escape(stem) + r"(?:s|es|d|ed|ing|ly)?"]
        if stem.endswith("e"):
            alts.append(re.escape(stem[:-1]) + "ing")
        body = "(?:" + "|".join(alts) + ")"
    return re.compile(rf"(?<![\w-]){body}(?![\w-])", re.IGNORECASE)


def _title_case(heading: str, names: Sequence[str]) -> bool:
    text = _plain(heading)
    text = re.sub(r"[\[\]*_`]", " ", text)
    for n in names:
        if n:
            text = re.sub(rf"(?<![\w]){re.escape(n)}(?![\w])", " ", text)
    words = re.findall(r"[A-Za-z][A-Za-z'’-]*", text)
    if len(words) < 2:
        return False
    content = [
        w
        for w in words[1:]
        if w.lower() not in _SMALL_WORDS and not re.search(r"[A-Z]", w[1:]) and len(w) > 1
    ]
    return len(content) >= 2 and all(w[0].isupper() for w in content)


def lint_file(
    path: str | Path,
    *,
    config: ContentConfig | None = None,
    today: date | None = None,
    known_names: Sequence[str] = (),
) -> list[Finding]:
    p = Path(path)
    return lint_text(
        p.read_text(encoding="utf-8"), name=str(path), config=config, today=today, known_names=known_names
    )


def lint_paths(
    paths: Sequence[str | Path],
    *,
    config: ContentConfig | None = None,
    today: date | None = None,
    known_names: Sequence[str] = (),
) -> Report:
    """Lint several drafts into one report. Unreadable files go to ``could_not_verify``."""
    report = Report(target=", ".join(str(p) for p in paths) or "drafts", checks=["content"])
    for path in paths:
        try:
            report.add(lint_file(path, config=config, today=today, known_names=known_names))
        except (OSError, UnicodeDecodeError) as exc:
            report.could_not_verify(f"{path}: could not read ({type(exc).__name__})")
    return report
