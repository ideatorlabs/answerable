# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.1] - 2026-12-07

### Changed

- New brand: a sticker logo (a magnifier with googly eyes), an animated README banner with an audit receipt and a
  stamp, a receipt card showing what one finding looks like, and matching badges, social card and favicon.
- The documentation site uses the same look (paper background, ink borders, hard shadows, pressable buttons), and
  the README opens with a short summary.
- The GitHub Action installs v0.1.1 by default.

No changes to the checks, the CLI or the Python API.

## [0.1.0] - 2026-12-04

### Added

- `answerable audit`: whole-site checks (robots.txt per RFC 9309, AI-crawler access, sitemap, llms.txt, page
  structure, answer-first leads, structured data), reported as findings with evidence, sources and check dates.
  No scores.
- AI-crawler registry from vendor documentation (OpenAI, Anthropic, Perplexity, Google, Microsoft, Apple, Meta,
  Amazon, DuckDuckGo, Mistral AI, Common Crawl), checked 2026-12-04.
- llms.txt checking and generation (llmstxt.org v2.1).
- `answerable lint` for drafts: answer-first, unsourced numbers, sources with checked dates, dates, plain language.
- The AI-answer matrix: record pasted answers, summarise named and cited rates per engine and month; an
  experimental OpenAI-compatible provider.
- The research cadence (`answerable today`) and one-file task log (`answerable log`).
- IndexNow submission (dry run by default) and PageSpeed Insights / local Lighthouse checks.
- The Answerable Agent Skill (`skills/answerable/`) with the full method.
- A GitHub Action for scheduled audits.

[Unreleased]: https://github.com/ideatorlabs/answerable/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/ideatorlabs/answerable/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/ideatorlabs/answerable/releases/tag/v0.1.0
