# Research protocol

Search, answer engines and crawler rules change month to month. A recommendation is only as good as the source it
rests on and the date that source was read.

## Labels

| Label | Meaning | May it be published? |
|---|---|---|
| Sourced | A URL you read this session, written as "(source, checked YYYY-MM-DD)" | Yes |
| Vendor claim | What a company says about its own product | Yes, labelled "according to <vendor>" |
| GUESS | Known from training or inference, not checked today | No. Turn it into a task to check |
| UNKNOWN | Needs data you don't have (search volume, traffic, backlinks, a paid tool) | Say UNKNOWN; never estimate |
| Could not verify | You tried and were blocked (quota, bot check, login) | Report it; don't work around it |

## Order of sources

1. **First-hand**: the standard (RFCs, schema.org), the engine's own documentation (Google Search Central, Bing
   Webmaster, OpenAI, Anthropic, Perplexity, Apple, Meta, Amazon, DuckDuckGo, Mistral), laws and regulators, a
   company's own pricing or product page.
2. **Measured**: the site's own Search Console, Bing Webmaster Tools and analytics exports, supplied by the user.
3. **Observed**: real search results and real AI answers you or the user saw today, with the query, engine, mode,
   language and location written down. Label search results by where they came from (for example "web search, US
   results").
4. **Secondary**: articles and studies. Use them to find first-hand sources, not instead of them.

## How a research block runs

1. Write the question you are answering.
2. Fetch the first-hand page. Quote the line that matters (short).
3. Record URL + checked date next to the fact, in the task or the page you write.
4. If two sources disagree, say so and prefer the first-hand one.
5. Re-check any vendor fact older than 30 days before using it again (`answerable log check` finds them).

## Tools-used line

End every run with one line per tool: what it was used for, how many calls, what it could not verify. For example:
`web search: competitor pages and SERPs, 6 calls, results are US-only · fetch: 5 vendor docs, 1 page did not
render · answerable audit: 25 pages · PageSpeed Insights: quota exceeded, could not verify`.

## Respect

Read-only outside the user's site. Don't get around bot checks, rate limits or logins. Don't scrape at volume: a
handful of pages per competitor is enough to see their structure, schema and sitemap.
