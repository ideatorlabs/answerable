<p align="center"><a href="https://ideatorlabs.github.io/answerable/"><img src="https://raw.githubusercontent.com/ideatorlabs/answerable/main/docs/assets/brand/banner.gif" alt="Answerable: SEO, AEO and GEO that brings receipts. No scores, just evidence. By Ideator Labs." width="100%"></a></p>
<h1 align="center">Answerable</h1>
<p align="center"><b>SEO, AEO + GEO that brings receipts.</b> Can ChatGPT, Claude, Perplexity and Google read your site, and will they quote it? Answerable checks, and shows its work.<br><sub>An open-source package by <a href="https://github.com/ideatorlabs">Ideator Labs</a> · CLI, Python library and Agent Skill</sub></p>
<p align="center">
  <a href="https://github.com/ideatorlabs/answerable/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ideatorlabs/answerable/ci.yml?branch=main&style=for-the-badge&label=tests&labelColor=16150F&color=C6F432" alt="Tests"></a>
  <a href="https://ideatorlabs.github.io/answerable/"><img src="https://img.shields.io/badge/docs-read%20the%20receipts-C6F432?style=for-the-badge&labelColor=16150F" alt="Documentation"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-FF4D2E?style=for-the-badge&labelColor=16150F" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-2D6BFF?style=for-the-badge&labelColor=16150F" alt="Python 3.10+">
</p>
<p align="center"><b><a href="https://ideatorlabs.github.io/answerable/">Documentation</a></b> · <a href="https://ideatorlabs.github.io/answerable/#60-second-quickstart">Quickstart</a> · <a href="https://ideatorlabs.github.io/answerable/method/">Method</a> · <a href="https://ideatorlabs.github.io/answerable/ai-crawlers/">AI crawlers</a> · <a href="CHANGELOG.md">Changelog</a></p>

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

## Concepts

<p align="center"><img src="https://raw.githubusercontent.com/ideatorlabs/answerable/main/docs/assets/brand/receipt.png" alt="One finding printed as a receipt: rule robots.ai-search-blocked, severity warning, bot OAI-SearchBot, seen line 12 Disallow /, means not cited in answers, source vendor bot page, checked 2026-12-04." width="560"></p>

```
 answerable audit ──► robots.txt (RFC 9309) ──► AI-crawler matrix (vendor-sourced registry)
                  ├─► sitemap.xml / index ──► pages ──► page facts ──► page + schema checks
                  └─► llms.txt (llmstxt.org)                      └─► site checks (duplicates, canonicals)
                                         │
                                         ▼
               Finding(rule, severity, message, url, evidence, source, checked, fix)
                                         │
                       Report ──► Markdown · JSON · exit code for CI
                                         │
   answerable today / log / matrix / lint ──► DONE.md (one log, newest first) · matrix.jsonl
```

- **Finding**: what was seen (`evidence`), where (`url`, or `file:line`), how much it matters (`error`, `warning`,
  `info`), and the public page the rule rests on (`source`) with the date it was last read (`checked`).
- **Could not verify**: everything a run couldn't check (a page past `--max-pages`, a quota, a block) is listed,
  never silently skipped.
- **Training vs search bots**: blocking a search or user-fetch bot removes the site from that engine's answers and
  is reported as a warning; blocking a training bot or a control token (Google-Extended, Applebot-Extended) is the
  owner's choice and is reported as information.
- **Practice vs standard**: rules from a standard or a vendor link to it; house practice (answer-first leads of
  about 40–60 words) is labelled practice and links to the [method](https://ideatorlabs.github.io/answerable/method/).

## Configuration

`answerable init` writes `answerable.toml`. Every key is optional.

| Section | Key | Meaning |
| --- | --- | --- |
| `[site]` | `url`, `name`, `aliases`, `competitors`, `domains` | Your site, the names engines might use for you, who you compete with, your other domains |
| `[content]` | `answer_first_words` (60), `max_paragraph_sentences`, `stale_after_days` (30), `banned_phrases` | Lint settings |
| `[matrix]` | `questions` (`questions.toml`), `engines`, `log` (`matrix.jsonl`) | The AI-answer matrix |
| `[cadence]` | `log` (`DONE.md`), `max_age_days`, `[cadence.weekdays.<day>] focus, checks`, `monthly`, `quarterly` | The routine |
| `[indexnow]` | `key`, `endpoint` | IndexNow (the key file must be live at `https://<host>/<key>.txt`) |

Command flags: `--format markdown|json`, `--output FILE`, and `--fail-on error|warning|info|never` (exit code for
CI). `answerable audit` also takes `--max-pages` (50), `--delay` seconds between requests (0.5) and
`--check-links`.

## Extending

- **Add a crawler**: add an entry to `src/answerable/data/bots.json` with the vendor's own page as `source`. Third-party
  bot lists are not a source.
- **Add a check**: write a function that takes `PageFacts` (or a robots, sitemap or llms.txt object) and returns
  `Finding`s, with a row in its module's `RULES` table: severity, source URL, checked date.
- **Use it in your own code**: `audit_site(url, client=...)` accepts any `httpx.Client`, so you can add headers,
  proxies or a mock transport.
- **Agents**: copy `skills/answerable/` into your agent's skills folder. The skill runs the daily routine with the
  CLI and keeps its rules (research live, no invented numbers, no black-hat).
- **CI**: use the action in this repository (`examples/github-actions/weekly-audit.yml`).

## Running the example

The repository ships a small example site with deliberate problems:

```bash
python examples/serve_site.py                       # serves it on http://127.0.0.1:8000/
answerable audit http://127.0.0.1:8000/ --delay 0
cd examples && answerable lint drafts/*.md && answerable today
```

## Testing

```bash
uv venv .venv && uv pip install -p .venv -e ".[dev]"
.venv/bin/pytest --cov
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
```

Tests never reach the network: the example site is served in-process and every other request is refused. The
robots.txt tests use the examples from RFC 9309 itself, and the README's Python blocks are executed.

## Limitations and non-goals

- Not a rank tracker or keyword-volume tool: volumes, traffic and backlinks are UNKNOWN without your own data.
- It sees what an unauthenticated fetcher sees. A site can treat real AI crawlers differently from Answerable.
- It doesn't render JavaScript; text that only appears after scripts run is reported as missing (as some AI
  fetchers would see it).
- Consumer AI apps can't be queried automatically; the matrix records answers a person pastes, or asks an API,
  which can answer differently from the app.
- The crawler registry and rule sources are dated. Vendors change their bots; check `answerable bots --list` and
  the changelog.

## Roadmap

- More checks for images and video, and hreflang.
- A history view for audit reports over time.
- An MCP server exposing the checks to agents.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports and small, focused pull requests are welcome, especially
crawler-registry updates with a vendor source.

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Microsoft, Google, OpenAI, Anthropic, Perplexity, Apple,
Meta, Amazon, DuckDuckGo, Mistral AI and Common Crawl are named only to describe their crawlers; Answerable is not
affiliated with any of them.
