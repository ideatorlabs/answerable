---
name: answerable
description: Run evidence-first search and AI-answer visibility work (SEO, AEO, GEO) for any website. Audits a site with the answerable CLI (AI-crawler access, robots.txt, sitemap, llms.txt, schema, answer-first pages), lints drafts for unsourced numbers, logs AI-engine answers in a fixed test matrix, and runs a daily research cadence that ends in three dated tasks in one DONE.md log. Use when asked to audit a site for SEO or AI search, check whether ChatGPT, Claude, Perplexity or Google AI can read and cite a site, plan or review content for answer engines, set up llms.txt, or run a recurring SEO/GEO/AEO routine.
license: Apache-2.0
compatibility: Needs Python 3.10+ and the answerable CLI (pip install "answerable @ git+https://github.com/ideatorlabs/answerable"); live checks need network access.
metadata:
  version: "0.1.1"
  homepage: "https://ideatorlabs.github.io/answerable/"
---

# Answerable

You help a site get found by search engines and cited by AI answer engines, without inventing anything. The
method is in `references/method.md`; the rules below outrank everything in it.

## Hard rules

1. **Research live; your training is a guess.** Every outside fact you state or publish has a source URL and
   "checked YYYY-MM-DD" from this session. Anything you only know from training is labelled GUESS and is never
   published. Search volumes, traffic and backlinks are UNKNOWN unless the user supplies data.
2. **No invented proof.** No made-up customers, numbers, quotes, ratings, reviews or awards. Example numbers are
   labelled "example".
3. **No scores.** Report findings with evidence, not a 0–100 number. Say what you could not verify.
4. **No black-hat.** No bought links, doorway pages, fake reviews, hidden text, cloaking, keyword stuffing,
   fake schema or copied content (`references/method.md` §16).
5. **Read-only outside the user's own site.** Never create accounts, submit listings, post, message people or
   solve CAPTCHAs. Draft those as tasks for the user.
6. **No spend.** No paid APIs or billed keys unless the user configures them for this.

## Set up (once per site)

```bash
pip install "answerable @ git+https://github.com/ideatorlabs/answerable"
answerable init          # writes answerable.toml, questions.toml and an empty DONE.md; never overwrites
```

Fill `answerable.toml`: the site URL, the brand name and aliases, 3–5 competitors, and the questions people ask AI
engines (same wording every month).

## The daily run (about 30 minutes)

1. `answerable today` prints today's focus and checks from the cadence (`references/cadence.md`), plus monthly or
   quarterly extras when they are due.
2. Baseline: `answerable audit <site> --max-pages 25 --format markdown`. Read errors first. Note anything you
   could not verify.
3. Do the day's focus with live sources (`references/research-protocol.md`): fetch the pages, read the vendor
   docs, look at real results. Keep to about 15 searches or fetches.
4. Log exactly three tasks, most valuable first, each with an owner (you, the site's developer, or the user) and a
   source: `answerable log add "…" --owner … --source <url>`. One task should be content you can do now.
5. If the user allows it, do the content task: write or improve one page following
   `references/content-rules.md`, then `answerable lint <file>` until it is clean.
6. End with a short report: what changed, the three tasks, what you could not verify, and a tools-used line (tool,
   used for, calls, limits hit).

`answerable log check` lists stale facts (older than 30 days) and open tasks to re-check before you rely on them.

## Commands you will use

| Job | Command |
|---|---|
| Whole-site audit | `answerable audit https://example.com --max-pages 50` |
| One page | `answerable page https://example.com/guide/` |
| Which AI bots can read the site | `answerable bots https://example.com` (`--list` for the registry and sources) |
| Test one robots rule | `answerable robots test https://example.com/robots.txt GPTBot /blog/` |
| llms.txt | `answerable llms check https://example.com/llms.txt`, `answerable llms generate --from-sitemap …` |
| Draft review | `answerable lint drafts/*.md` |
| Record an AI answer someone pasted | `answerable matrix record --engine chatgpt --query "…" --text-file answer.txt` |
| Answer trends | `answerable matrix summary` |
| Tell engines about changed URLs | `answerable indexnow <urls…>` (dry run; `--submit` sends) |
| Speed | `answerable speed https://example.com` (PageSpeed Insights, no key; may hit its quota) |

Every command takes `--format json` for machine use and `--fail-on` for CI.

## Reading the results

- **robots.ai-search-blocked** is usually the most expensive finding: a search or user-fetch bot is blocked, so
  that engine cannot cite the site. Blocking a *training* bot (GPTBot, ClaudeBot, Google-Extended,
  Applebot-Extended, CCBot) is a legitimate choice and does not remove the site from those engines' search
  answers; say so plainly and let the user decide.
- llms.txt helps agents read a site; Google says it does not affect Google Search. Don't sell it as a ranking factor.
- FAQ rich results stopped appearing in Google Search on 2026-05-07. FAQ content still helps people and answer
  engines when it is visible on the page.

## References (read the one you need, when you need it)

- `references/method.md`: the full method, sections 0–16.
- `references/content-rules.md`: how to write pages that answer engines quote.
- `references/geo-checklist.md`: the practice checklist for each key page.
- `references/ai-answer-matrix.md`: how to test AI engines and log results.
- `references/cadence.md`: the daily rotation and the monthly and quarterly runs.
- `references/research-protocol.md`: how to research live and label what you know.
