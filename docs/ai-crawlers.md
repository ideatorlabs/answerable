# AI crawlers

The registry `answerable bots` uses, generated from `src/answerable/data/bots.json`. Each row comes from the vendor's own page, read on 2026-12-04. Vendors add, rename and split bots: re-check monthly.

**Purpose**: training feeds models; search builds an index used in answers; user-fetch is a request made on behalf of one user; control is a robots.txt token that is not a crawler. **Robots**: what the vendor states; *unstated* means the page gives an opt-out rule without saying the bot always obeys.

| Token | Vendor | Purpose | Robots | Used for | Source |
|---|---|---|---|---|---|
| `GPTBot` | OpenAI | training | unstated | ChatGPT | [vendor page](https://developers.openai.com/api/docs/bots) |
| `OAI-SearchBot` | OpenAI | search | unstated | ChatGPT search | [vendor page](https://developers.openai.com/api/docs/bots) |
| `ChatGPT-User` | OpenAI | user-fetch | may-ignore | ChatGPT | [vendor page](https://developers.openai.com/api/docs/bots) |
| `OAI-AdsBot` | OpenAI | ads | unstated | ChatGPT ads | [vendor page](https://developers.openai.com/api/docs/bots) |
| `ClaudeBot` | Anthropic | training | obeys | Claude | [vendor page](https://support.claude.com/en/articles/8896518) |
| `Claude-SearchBot` | Anthropic | search | obeys | Claude | [vendor page](https://support.claude.com/en/articles/8896518) |
| `Claude-User` | Anthropic | user-fetch | obeys | Claude | [vendor page](https://support.claude.com/en/articles/8896518) |
| `PerplexityBot` | Perplexity | search | unstated | Perplexity | [vendor page](https://docs.perplexity.ai/guides/bots) |
| `Perplexity-User` | Perplexity | user-fetch | may-ignore | Perplexity | [vendor page](https://docs.perplexity.ai/guides/bots) |
| `Googlebot` | Google | search | obeys | Google Search, AI Overviews, AI Mode | [vendor page](https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers) |
| `Google-Extended` | Google | training | control | Gemini (training and grounding use) | [vendor page](https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers) |
| `Google-CloudVertexBot` | Google | other | obeys | Vertex AI Agents (owner-requested crawls) | [vendor page](https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers) |
| `GoogleOther` | Google | other | obeys | Google research and product teams | [vendor page](https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers) |
| `bingbot` | Microsoft | search | unstated | Bing, Copilot | [vendor page](https://www.bing.com/webmasters/help/which-crawlers-does-bing-use-8c184ec0) (unverified) |
| `Applebot` | Apple | search | obeys | Siri, Spotlight, Safari | [vendor page](https://support.apple.com/en-us/119829) |
| `Applebot-Extended` | Apple | training | control | Apple foundation models | [vendor page](https://support.apple.com/en-us/119829) |
| `meta-externalagent` | Meta | training | unstated | Meta AI | [vendor page](https://developers.facebook.com/docs/sharing/webmasters/web-crawlers/) |
| `meta-webindexer` | Meta | search | unstated | Meta AI search | [vendor page](https://developers.facebook.com/docs/sharing/webmasters/web-crawlers/) |
| `meta-externalfetcher` | Meta | user-fetch | may-ignore | Meta AI | [vendor page](https://developers.facebook.com/docs/sharing/webmasters/web-crawlers/) |
| `meta-externalads` | Meta | ads | unstated | Meta ads | [vendor page](https://developers.facebook.com/docs/sharing/webmasters/web-crawlers/) |
| `Amazonbot` | Amazon | training | obeys | Amazon products, Alexa | [vendor page](https://developer.amazon.com/amazonbot) |
| `Amzn-SearchBot` | Amazon | search | obeys | Alexa search | [vendor page](https://developer.amazon.com/amazonbot) |
| `Amzn-User` | Amazon | user-fetch | may-ignore | Alexa | [vendor page](https://developer.amazon.com/amazonbot) |
| `DuckAssistBot` | DuckDuckGo | search | unstated | DuckDuckGo AI-assisted answers | [vendor page](https://duckduckgo.com/duckduckgo-help-pages/results/duckassistbot) |
| `MistralAI-User` | Mistral AI | user-fetch | unstated | Mistral (Vibe) | [vendor page](https://docs.mistral.ai/robots) |
| `MistralAI-Index` | Mistral AI | search | unstated | Mistral (Vibe) search | [vendor page](https://docs.mistral.ai/robots) |
| `MistralAI-Training` | Mistral AI | training | unstated | Mistral models | [vendor page](https://docs.mistral.ai/robots) |
| `CCBot` | Common Crawl | training | unstated | Open dataset used by many model builders | [vendor page](https://commoncrawl.org/ccbot) |

Blocking a search or user-fetch bot removes the site from that engine's answers. Blocking a training bot or control token opts out of training only; it is the owner's choice.
