# Cadence

Small daily runs beat a yearly audit. Each run ends in three dated tasks in one file, `DONE.md`, newest first.
`answerable today` prints the day's plan from `answerable.toml`; these are the defaults.

## Every day

Baseline: the home page, `/robots.txt`, `/sitemap.xml`, `/llms.txt` and three rotating pages. Then the day's
focus. Then three tasks: one content task you can do now, one site or on-page task, and at most one task for the
user (an account, a listing, a decision).

| Day | Focus | Method sections |
|---|---|---|
| Monday | Technical health and Search Console: striking-distance queries (positions 8–20), crawl errors, indexing | §2, §3, §5 |
| Tuesday | Content gaps: questions people ask that no page answers well; refresh the weakest answer | §4, §9 |
| Wednesday | Competitors: sitemap, new pages, schema, pricing and positioning changes | §6 |
| Thursday | Entity and listings: one sentence everywhere, profiles, directories engines cite | §8 |
| Friday | GEO: crawler access, two questions from the AI-answer matrix | §7, §11 |
| Saturday | Linkable assets and original data: tools, datasets, templates others cite | §12 |
| Sunday | Refresh and internal links: update the oldest important page for real; measurement notes | §13, §14 |

## First run of each month

- The full AI-answer matrix (every question, every engine you can reach, plus the user's pasted answers).
- Competitor watch: three competitors, what changed and what you change in response.
- AI landscape scan: what the engines and Search Console / Bing Webmaster Tools changed this month, from their own
  blogs and docs. One line each: "what changed → what we change".
- Crawler registry re-check: vendor bot pages (`answerable bots --list` shows the sources).
- The month's numbers from Search Console, Bing Webmaster Tools and analytics, if the user shares them.

## Each quarter

A full crawl (`answerable audit --max-pages 500`), a keyword and question refresh by intent, the seasonal calendar
for the next quarter, and a review of the method itself.

## The log

`DONE.md` is the only notes file. Each day is a dated section, newest first; tasks are `- [ ]` / `- [x]` lines
with the owner and a source. No per-day files, no separate decision docs. `answerable log check` flags facts older
than 30 days and tasks left open too long.

## Scheduling it

- **An agent**: schedule the daily run with this skill (for example a daily scheduled task in your agent app, or a
  cron job that starts your agent with "Run the Answerable daily routine for answerable.toml").
- **CI**: the GitHub Action in the repository runs `answerable audit` on a schedule and fails on errors, so
  regressions show up as a red check.
