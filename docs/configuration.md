# Configuration

`answerable init` writes `answerable.toml`. Every key is optional.

| Section | Key | Meaning |
| --- | --- | --- |
| `[site]` | `url`, `name`, `aliases`, `competitors`, `domains` | Your site, the names engines might use for you, who you compete with, your other domains |
| `[content]` | `answer_first_words` (60), `max_paragraph_sentences`, `stale_after_days` (30), `banned_phrases` | Lint settings |
| `[matrix]` | `questions` (`questions.toml`), `engines`, `log` (`matrix.jsonl`) | The AI-answer matrix |
| `[cadence]` | `log` (`DONE.md`), `max_age_days`, `[cadence.weekdays.<day>] focus, checks`, `monthly`, `quarterly` | The routine |
| `[indexnow]` | `key`, `endpoint` | IndexNow (the key file must be live at `https://<host>/<key>.txt`) |

Command flags: `--format markdown|json`, `--output FILE`, and `--fail-on error|warning|info|never` (exit code for
CI). `answerable audit` also takes `--max-pages` (50), `--delay` seconds between requests (0.5) and
`--check-links`.
