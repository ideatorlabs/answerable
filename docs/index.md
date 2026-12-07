---
hide:
  - navigation
---

<div class="pop-hero" markdown>
<img src="assets/brand/banner.gif" alt="Answerable: SEO, AEO + GEO that brings receipts. By Ideator Labs." width="1280" height="420">
<p class="pop-by">An open-source package by <a href="https://ideatorlabs.github.io/">Ideator Labs</a></p>
[Get started](#install){ .md-button .md-button--primary }
[GitHub](https://github.com/ideatorlabs/answerable){ .md-button }
</div>

## Why it exists

> **tl;dr** AI answer engines either cite your site or they don't. Answerable tells you why, with receipts: what it
> saw, the rule's source, and the date that source was checked. No scores. No vibes. No cap.

People now ask ChatGPT, Claude, Perplexity, Gemini and Google's AI answers as often as they search. Whether those
engines can read your site, and whether they name and cite you, depends on details that change month to month:
which crawlers you allow, how your pages answer questions, what your structured data says. Most tools reduce this to
a score. Answerable gives you the evidence instead (what it saw, the rule's source and the date that source was
checked) and a small daily routine that keeps the work current.

## Features

- **Site audit** (`answerable audit`): robots.txt read exactly as RFC 9309 specifies (longest match, allow on ties,
  `*` and `$`, 4xx and 5xx rules), the sitemap, llms.txt, and every page's title, description, canonical,
  `noindex`, headings, language, dates, answer-first lead and structured data.
- **AI-crawler access** (`answerable bots`): which of 28 AI agents from OpenAI, Anthropic, Perplexity, Google,
  Microsoft, Apple, Meta, Amazon, DuckDuckGo, Mistral AI and Common Crawl can read a path, and the exact robots.txt
  line that decides it. Each bot links to its vendor's own page, with the purpose the vendor states (training,
  search, user request) and the date it was checked.
- **llms.txt**: check a file against the llmstxt.org format and generate one from your sitemap.
- **Content lint** (`answerable lint`): answer-first openings, numbers without a source, sources without a checked
  date, missing dates, hype words, long paragraphs, Title Case headings. Markdown or HTML.
- **The AI-answer matrix** (`answerable matrix`): ask fixed questions every month, record each engine's answer
  (pasted, or through an OpenAI-compatible API), and see how often you are named and cited, per engine and month.
- **A research routine** (`answerable today`, `answerable log`): a focus for each weekday, monthly and quarterly
  runs, three tasks a day in one `DONE.md`, and a check for facts older than 30 days.
- **IndexNow and speed**: notify engines of changed URLs (dry run by default); PageSpeed Insights without a key, or
  your local Lighthouse.
- **An Agent Skill**: the whole method as a `SKILL.md` folder for agents that support the
  [Agent Skills](https://agentskills.io/specification) format.
- **A GitHub Action** to run the audit on a schedule.
- **No scores, no paid APIs, no telemetry.** Runtime dependencies: `httpx` (and `tomli` on Python 3.10).

## Install

```bash
pip install answerable
```

> Until the first PyPI release, install straight from GitHub:
> `pip install "answerable @ git+https://github.com/ideatorlabs/answerable"`

## 60-second quickstart

```bash
answerable audit https://example.com --max-pages 25      # findings with evidence, sources and dates
answerable bots https://example.com                      # which AI crawlers can read the site, and why
answerable llms check https://example.com/llms.txt
answerable init --url https://example.com --name "Example Co"   # answerable.toml, questions.toml, DONE.md
answerable today                                         # today's focus and checks
answerable lint drafts/*.md                              # answer-first, sourced numbers, dates
```

The same checks from Python, with no network needed:

```python
from answerable import RobotsTxt, access_matrix

robots = RobotsTxt.parse(
    "User-agent: GPTBot\nDisallow: /\n\n"
    "User-agent: OAI-SearchBot\nAllow: /\n\n"
    "User-agent: *\nDisallow: /drafts/\n"
)
for row in access_matrix(robots, "/guides/pricing/"):
    if row.bot.vendor == "OpenAI":
        print(f"{row.bot.token:15} {row.bot.purpose:10} allowed={row.allowed}  {row.decided_by}")
```

```python
from answerable import lint_text

draft = "# How much does it cost?\n\nOur tool cuts costs by 35% for most teams.\n"
for finding in lint_text(draft, name="pricing.md"):
    print(finding.severity, finding.rule, finding.url, "-", finding.message)
```
