# The Answerable method

A working method for getting a website found by search engines and named and cited by AI answer engines (SEO,
AEO and GEO), run as small daily steps with every fact sourced and dated. Sections are referenced as §N from the
cadence and the skill.

Facts in this document were checked on 2026-12-04 unless a section says otherwise. Re-check before relying on
them: engines change their rules often.

## §0 Rules, tools and limits

**Rules (they outrank every other section).**

1. Research live. Every outside fact carries a source URL and a checked date. Training-only knowledge is a GUESS
   and is never published (`research-protocol.md`).
2. No invented proof: customers, numbers, quotes, ratings, reviews, awards. Examples are labelled.
3. No scores. Findings with evidence, plus what could not be verified.
4. Read-only outside your own site; draft accounts, listings and outreach for a person to do.
5. No spend unless the owner decides it.
6. No black-hat (§16).

**A tool for each job.** Write down, for your setup, which tool does each job and its limits.

| Job | Free tool | Typical limit |
|---|---|---|
| Inventory, status codes, headers, robots, sitemaps, schema, page structure | `answerable audit` / `page` / `bots` | Sees what an unauthenticated fetcher sees; a spoofed user agent proves only that the host doesn't block by user agent |
| Performance and Core Web Vitals | PageSpeed Insights (no key), or a local Lighthouse | The keyless API shares a quota and may refuse; field data exists only for sites with enough traffic |
| Real search results | A web search tool, or a person in a private window | Results depend on region and personalisation; label them |
| Queries, clicks, positions, indexing | Google Search Console, Bing Webmaster Tools | Need site verification by the owner |
| Search volume, keyword difficulty, backlinks | Paid tools or Google's Keyword Planner | UNKNOWN without them; never estimate |
| AI answers | The AI-answer matrix (§11) | Consumer apps need a person; APIs differ from apps |

## §1 Entity and canonical wording

Decide one sentence that says what the organisation is, and one for each product. Use them word for word on the
home page, About page, schema (`Organization.description`), llms.txt, social and directory profiles. List the
official profiles in `sameAs`. Check for name collisions: other companies with your name, and what engines say
when asked "What is <name>?".

## §2 Crawl and technical health

Run `answerable audit`. In order of cost:

1. Pages that fail (4xx/5xx), robots.txt that is unreachable (crawlers then treat everything as disallowed,
   RFC 9309), search or user-fetch bots blocked.
2. Missing or wrong canonicals, `noindex` on pages that should rank, duplicate titles and descriptions.
3. Titles, descriptions, one H1, heading order, `lang`, images without alt text.
4. Structured data that doesn't parse or doesn't match the visible page.
5. Speed: PageSpeed Insights for the home page and the top templates.

Server-render the text that matters: some fetchers don't run JavaScript.

## §3 Measurement

- **Google Search Console** and **Bing Webmaster Tools**: verify the site; submit the sitemap. Bing's index also
  feeds Copilot.
- **IndexNow**: a key file at the site root and a ping for changed URLs (`answerable indexnow`); submissions are
  shared among participating engines.
- **Analytics**: a cookieless tool is enough to see which pages bring visits from search and from AI engines
  (referrers such as chatgpt.com, perplexity.ai, copilot.microsoft.com, gemini.google.com).
- **Monthly numbers**: clicks, impressions, average position for the top queries; pages indexed; AI referrals; the
  matrix summary (§11). Same table every month in `DONE.md`.

## §4 Questions and keywords by intent

Group what people search and ask by intent: **money** (buy, price, vs, alternative), **problem** (how to, why,
what is), **comparison**, **brand**, and **local or language** variants when they apply. For each group record the
real wording people use (from Search Console queries, real search suggestions, forums and the AI-answer matrix).
Volumes are UNKNOWN without data; rank by fit and intent instead.

## §5 Striking distance

From Search Console: queries where a page ranks between about 8 and 20 with impressions. Improve that page's answer
to that exact query (answer-first paragraph, a heading that matches the question, a table or steps), add internal
links to it, and re-check in four weeks.

## §6 Competitors

Pick three to five. Monthly, read their sitemap, new pages, schema, pricing page and positioning (a handful of
fetches each, never at volume). Record "what changed → what we change". A comparison page lists facts with links to
each competitor's own page and a visible check date, with no quality claims.

## §7 GEO: crawlers and practice

**Crawler access.** Know which bots read your site and for what. Search and user-fetch bots put you in answers;
training bots feed models. Blocking a training bot does not remove you from that vendor's search answers.
`answerable bots` prints the matrix for your robots.txt with the vendor source for each bot; the registry is in
the package and dated. Several user-initiated fetchers say robots.txt may not apply to them.

**Practice.** Apply `geo-checklist.md` to every key page. Research on generative engines reports visibility gains
from adding statistics, quotations and citations, with results varying by domain (Aggarwal et al., "GEO:
Generative Engine Optimization", KDD 2024, https://arxiv.org/abs/2311.09735). Use only real ones.

**llms.txt.** A Markdown file at `/llms.txt`: an H1 with the name, a blockquote summary, optional details, and H2
sections listing links (https://llmstxt.org/). It helps agents; Google says it is not needed for Google Search and
does not affect ranking (Search Central documentation updates). Keep it exact and current.

## §8 Entity, profiles and listings

Same entity sentence everywhere (§1). Claim the free profiles that matter for your field. Find the pages engines
already cite for your questions (§11 `cited_urls`) and make sure you are listed there accurately. A person creates
accounts and submits listings; the run drafts them.

## §9 Content

Follow `content-rules.md`. Organise content in clusters: a hub page per topic, a pillar page that answers the main
question fully, and supporting pages for each narrower question, all linked. Prefer one excellent page over many
thin ones. Refresh real pages instead of publishing near-duplicates.

## §10 Structured data

| Page type | Types |
|---|---|
| Home | Organization (name, url, logo, sameAs, description), WebSite |
| Article or guide | Article / BlogPosting (headline, datePublished, dateModified, author, publisher, image), BreadcrumbList |
| Product or software | Product or SoftwareApplication (Offer only with a real, visible price), BreadcrumbList |
| Questions page | FAQPage only when the same questions are visible |

Google stopped showing FAQ rich results on 2026-05-07 (Search Central documentation updates); FAQPage is still
valid schema.org. Never mark up ratings, reviews or prices that are not on the page.

## §11 The AI-answer matrix

Follow `ai-answer-matrix.md`: fixed questions, asked monthly in every engine you can reach, one row per answer,
reported as counts and rates per engine and month.

## §12 Linkable assets and original data

Things others cite: a free tool that runs in the browser, an original dataset or benchmark with its method, a
template, a glossary. Each gets its own page, schema and a plain description of how it was made.

## §13 Internal links and architecture

Every important page is within three clicks of the home page and linked from its hub. Descriptive anchor text.
No orphan pages (in the sitemap but linked from nowhere). Breadcrumbs that match the URL structure.

## §14 Cadence and the log

Follow `cadence.md`: a daily run with a rotating focus, a monthly run (matrix, competitors, landscape, crawler
registry) and a quarterly run (full crawl, questions refresh, seasons). One log file, `DONE.md`, newest first.

## §15 Outputs

Each run ends with: what changed, three tasks (owner and source each), what could not be verified, and a
tools-used line. A full audit report adds: errors, warnings, info (from `answerable audit`), the crawler matrix,
the structured-data plan, the content plan for the next month, and the next 30/60/90 days as tasks.

## §16 No black-hat, ever

No bought links or link swaps, private blog networks, doorway pages (one template per city or keyword with nothing
new on it), fake or incentivised reviews, review gating, astroturfing or upvote rings, hidden text, cloaking,
auto-generated thin pages, keyword stuffing, structured data that isn't on the page, or copying anyone's content.
