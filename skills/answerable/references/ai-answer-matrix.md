# The AI-answer matrix

The only honest way to know whether answer engines name and cite you is to ask them the same questions, the same
way, every month, and write down what they said.

## The questions

Keep 6–12 questions in `questions.toml`, worded exactly as a buyer would ask, and never reword them (rewording
breaks the trend). Mix:

- **Brand**: "What is Example Co?" (tests whether engines know you and describe you correctly)
- **Category**: "Best <category> tools for <who>" (tests whether you are named among options)
- **Problem**: "How do I <job your product does>?" (tests whether your guide is cited)
- **Comparison**: "<You> vs <competitor>"

## Where the answers come from

| Engine | How to get the answer |
|---|---|
| Engines you can query from the session (web search tools) | Ask directly; label the mode and region |
| ChatGPT, Gemini, Perplexity, Copilot, Google AI Overviews / AI Mode, Meta AI, Claude apps | A person asks in a private window, signed out or with memory off, and pastes the answer and cited links; `answerable matrix record --text-file` turns each into a row |
| APIs (optional, experimental) | `answerable matrix ask` with an OpenAI-compatible endpoint and a key the user provides. API answers can differ from the consumer apps; keep them in their own `mode` |

## One row per answer

`date · engine · mode · language · location · query · named · position · described · accurate · competitors ·
cited_urls · source`

- **named**: is the brand (or an alias) mentioned?
- **position**: the order of first mention among the brand and the listed competitors.
- **accurate**: yes, no, partly, unknown. Inaccurate descriptions are tasks: fix the source pages the engine relies
  on.
- **cited_urls**: every link the answer shows. Pages that answers keep citing for your questions (directories,
  reviews, Q&A, documentation) are where to be listed and accurate.

`answerable matrix summary` reports, per engine and month, how many questions were asked, how often you were named
and cited, and which competitors were named most. It does not compute a score.

## Reading the trend

Answers vary between runs and users. Look at the same question across months, not one answer. A single month of
data is a baseline, not a result.
