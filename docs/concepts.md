# Concepts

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
