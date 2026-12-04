# Agent Skill

Answerable ships the method as an [Agent Skill](https://agentskills.io/specification): a folder with a `SKILL.md` and reference files that any agent supporting the format can load. It tells the agent how to run the daily routine with the `answerable` CLI and the rules it must keep.

## Install

Copy `skills/answerable/` from the repository into your agent's skills folder (for example `~/.claude/skills/answerable/` for Claude Code, or `.claude/skills/answerable/` in a project), and install the CLI:

```bash
pip install "answerable @ git+https://github.com/ideatorlabs/answerable"
```

Then ask your agent to "run the Answerable daily routine for this site", or schedule that prompt.

## SKILL.md

```markdown
--8<-- "skills/answerable/SKILL.md"
```

## Reference files

| File | What it holds |
|---|---|
| `references/method.md` | The full method, sections 0 to 16 ([Method](method.md)) |
| `references/content-rules.md` | How to write pages answer engines quote |
| `references/geo-checklist.md` | The practice checklist for each key page |
| `references/ai-answer-matrix.md` | How to test AI engines and log the results |
| `references/cadence.md` | The daily rotation and the monthly and quarterly runs |
| `references/research-protocol.md` | How to research live and label what you know |
