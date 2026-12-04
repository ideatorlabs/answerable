# Landscape: how Answerable fits with other tools

Answerable does one thing other tools mostly don't: it turns SEO, AEO and GEO into a dated routine where every
finding names its source. It is meant to sit next to the tools below, not replace them. Descriptions are each
project's own, from its GitHub page, checked 2026-12-04.

## Tools to use alongside it

| Tool | What it says it does | Use it for | How it pairs with Answerable |
|---|---|---|---|
| [Lighthouse](https://github.com/GoogleChrome/lighthouse) (Apache-2.0) | "Automated auditing, performance metrics, and best practices for the web." | Performance, accessibility, a page-level SEO pass | `answerable speed --local` runs your installed Lighthouse; `answerable speed` uses PageSpeed Insights without a key |
| [Unlighthouse](https://github.com/harlan-zw/unlighthouse) (MIT) | "Run Google Lighthouse on your entire site." | Lighthouse across every page | Run it for site-wide performance; Answerable covers crawler access, llms.txt, schema and content rules |
| [SEOnaut](https://github.com/StJudeWasHere/seonaut) (MIT, Go) | "Open source SEO audit tool." | A self-hosted crawler with a web UI | Pair for long-running crawls with history; Answerable adds the AI-crawler matrix and the research routine |
| [advertools](https://github.com/eliasdabbas/advertools) (MIT, Python) | "online marketing productivity and analysis tools" | Large crawls, log-file and sitemap analysis in pandas | Use for analysis at scale; Answerable's findings are JSON, easy to join |
| [llms-txt](https://github.com/AnswerDotAI/llms-txt) (Apache-2.0) | "The /llms.txt file, helping language models use your website" | The reference for the llms.txt proposal | Answerable checks and generates files to that proposal (v2.1) |
| [google/robotstxt](https://github.com/google/robotstxt) (Apache-2.0, C++) | "Google's robots.txt parser and matcher as a C++ library" | Exactly how Google reads robots.txt | Answerable's Python parser follows RFC 9309 (longest match, allow on ties); use Google's for a second opinion |
| [Agent Skills](https://github.com/agentskills/agentskills) (Apache-2.0) | "Specification and documentation for Agent Skills" | The SKILL.md format | The Answerable skill follows this specification |

Search Console and Bing Webmaster Tools are not open source but are free, and they are the only first-hand source
for your queries, clicks and indexing. The method assumes you use both (§3).

## Other open-source GEO tools

Several projects score sites for AI-search readiness. The [awesome-open-geo](https://github.com/cport1/awesome-open-geo)
list collects OSI-licensed, self-hostable ones. Two examples, in their own words:
[geo-optimizer-skill](https://github.com/Auriti-Labs/geo-optimizer-skill) "audits how ready a site is for AI answer
engines (crawler access, structured data, content, discovery) and samples citations", and
[geo-audit](https://github.com/lyh905/geo-audit) audits "llms.txt, AI crawler access, sitemap, structured data".

Where Answerable differs, by design:

- **No score.** A number hides which fact it rests on and how old that fact is. Answerable reports findings with
  the evidence seen, the rule's source and the date that source was checked, plus what it could not verify.
- **A dated crawler registry.** Each AI bot links to its vendor's own page, with the purpose the vendor states and
  whether the vendor says it obeys robots.txt. Blocking a training bot is reported as a choice, not an error.
- **The routine, not just the audit.** A daily focus, monthly and quarterly runs, three tasks a day in one log, and
  a check that flags facts older than 30 days.
- **AI answers measured over time.** Fixed questions, one row per answer, counts and rates per engine and month.
- **Content rules you can lint.** Answer-first leads, numbers with sources, sources with checked dates.

## Facts that changed recently

- Google stopped showing FAQ rich results in Search on 2026-05-07 (Search Central documentation updates,
  https://developers.google.com/search/updates, checked 2026-12-04).
- Google's documentation says llms.txt is not needed for Google Search and does not affect ranking (same source).
- OpenAI lists four agents, including OAI-AdsBot, and says robots.txt rules may not apply to the user-initiated
  ChatGPT-User (https://developers.openai.com/api/docs/bots, checked 2026-12-04).
- Anthropic lists ClaudeBot (training), Claude-SearchBot (search) and Claude-User (user requests), each controlled
  separately (https://support.claude.com/en/articles/8896518, checked 2026-12-04).
- Mistral AI lists separate user, index and training agents (https://docs.mistral.ai/robots, checked 2026-12-04).
