# GEO practice checklist

Generative engines answer from what they can fetch and what their index trusts. Apply this to every key page.
`answerable audit` checks the items marked (audit).

| Practice | Why | Check |
|---|---|---|
| Search and user-fetch bots can read the page | An engine can't cite what it can't fetch. Blocking a search bot (OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot, bingbot, Applebot) removes you from that engine's answers | (audit) `answerable bots` |
| Training bots: a deliberate choice | Blocking GPTBot, ClaudeBot, Google-Extended, Applebot-Extended or CCBot opts out of training, not out of search answers. Decide, write it down | (audit) |
| Server-rendered HTML | Some fetchers don't run JavaScript. Key text, headings and links should be in the HTML | (audit) visible text present |
| Answer-first paragraphs | Engines quote short, self-contained passages | (audit) lead length; (lint) drafts |
| Question headings with direct answers | Matches how people ask engines | (audit) |
| Sourced statistics and quotations | Research on generative engines reports visibility gains from adding statistics, quotations and citations, varying by topic ([GEO, KDD 2024](https://arxiv.org/abs/2311.09735)). Use only real ones | (lint) unsourced numbers |
| Tables for comparisons, steps and specs | Easy to lift and attribute | manual |
| Visible published and updated dates | Freshness, and trust in time-sensitive answers | (audit) |
| One entity sentence, the same everywhere | Ties mentions to one entity | manual |
| Structured data that matches the page | Helps parsers; mismatched schema is a trust problem | (audit) |
| Indexed in Google and Bing | Several engines draw on these indexes; Bing also feeds Copilot | Search Console, Bing Webmaster Tools |
| IndexNow for changed URLs | Fast discovery by participating engines | `answerable indexnow` |
| Listed where engines already look | Directories, registries and Q&A pages that answers cite for your questions | the AI-answer matrix shows which |
| Original data or tools | Engines need something only you have to cite | manual |
| llms.txt kept exact | Cheap and helps agents; Google says it does not affect Google Search | (audit) |
| Markdown versions of key pages | Clean text for agents (`page.md`, linked with `rel="alternate" type="text/markdown"`) | (audit) |

Re-check the crawler registry monthly: vendors add, rename and split bots (`answerable bots --list` shows each
source and the date it was checked).
