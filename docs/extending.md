# Extending

- **Add a crawler**: add an entry to `src/answerable/data/bots.json` with the vendor's own page as `source`. Third-party
  bot lists are not a source.
- **Add a check**: write a function that takes `PageFacts` (or a robots, sitemap or llms.txt object) and returns
  `Finding`s, with a row in its module's `RULES` table: severity, source URL, checked date.
- **Use it in your own code**: `audit_site(url, client=...)` accepts any `httpx.Client`, so you can add headers,
  proxies or a mock transport.
- **Agents**: copy `skills/answerable/` into your agent's skills folder. The skill runs the daily routine with the
  CLI and keeps its rules (research live, no invented numbers, no black-hat).
- **CI**: use the action in this repository (`examples/github-actions/weekly-audit.yml`).
