# Install Experiment Proposer (instructions for your AI agent)

You are a coding agent (Claude Code, Cursor, Gemini or similar) setting up Experiment Proposer for the
person you are working with. At the end they have a local app that ranks their backlog of A/B test
ideas every week into briefs they approve or reject. Nothing runs an experiment on its own.

How to work:

- Ask one short question at a time. Offer a sensible default so they can just say yes.
- Do the technical work yourself. Never ask them to edit a file.
- Their experiment data stays on this machine. With `judge: llm` the evidence pack (past test titles
  and numbers, idea titles) is sent to the model provider: say so before you turn it on. Replies are
  cached in `.proposer/llm_cache.json` (git ignores it), with a spend cap of `llm_budget_usd` per model.
- API keys are secrets: read them from the environment or the OS keychain, never write them to a file,
  never print them.
- Ask before you install a background job or anything outside this folder.

## 1. Install

If you were given only the link, clone it first (ask where they keep projects):

```bash
git clone https://github.com/bassamcz/experiment-proposer.git && cd experiment-proposer
```

```bash
./run.sh
```

It needs [uv](https://docs.astral.sh/uv/) (install it if `uv` is missing). It builds `.venv`, runs the
tests and the eval. All tests must pass before you go on.

## 2. Ask these questions

1. **Where are the past test results?** An experimentation tool export (GrowthBook, Optimizely,
   Statsig, Eppo, a spreadsheet), or a warehouse table. You need per test: name, page, audience,
   dates, users and conversions in each arm.
2. **Where is the idea backlog?** A sheet, a ticket board export, a doc. Each idea needs a title and
   the page it would change.
3. **What changed on the site lately?** A changelog or release notes, so ideas already live are set aside.
4. **What is the main conversion?** Default: a session that buys. Use the one their tests were judged on.
5. **Rules or an LLM to judge relatedness?** Rules run offline. The LLM reads meaning (two differently
   worded ideas that pull the same lever) and ranked about twice as well in the eval; see README,
   "How we know the ranking is right". Default: llm, unless their data must not leave the machine.

## 3. Shape the data

Write one folder (for example `my-data/`, outside the repo or listed in `.git/info/exclude`) with four CSV files:

`experiments.csv`, one row per finished test:

| id | title | surface | segment | start | end | users_control | users_variant | orders_control | orders_variant | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Guest checkout without account creation | cart | all | 2026-01-25 | 2026-02-22 | 3658 | 3658 | 2428 | 2493 | inconclusive |

`ideas.csv`, the backlog: `id, title, surface, segment`.

`shipped.csv`, the release log: `date, change` (free text).

`reach.csv`, one row per surface and segment the ideas use: `surface, segment, weekly_sessions, conversion`
(sessions that reach that page in a normal week, and the share of them that convert).

- `surface` is a page type in their words (for example cart, product, listing). Use the same words in all files.
- `segment` is `all` or an audience (for example a traffic source). Every surface and segment used in
  `experiments.csv` and `ideas.csv` needs a row in `reach.csv`.
- `verdict` is `won`, `lost` or `inconclusive`, as the team called it.
- If their data is in a warehouse, write the SQL that produces these shapes and save it next to the CSVs.

## 4. Write the config

Write `proposer.local.yaml` in this folder (git ignores it). Each key replaces the one in `proposer.yaml`:

```yaml
data_dir: /path/to/my-data
judge: rules            # or llm
provider: anthropic     # for llm: anthropic (ANTHROPIC_API_KEY) or deepseek (DEEPSEEK_API_KEY)
model: claude-sonnet-5-5
run_every_days: 7
```

## 5. Test it and show them

```bash
.venv/bin/python proposer.py /path/to/my-data
```

It prints the ranking. An error names the missing file, column or reach row: fix the CSVs and run it
again. Read the top 5 back to them and check the cited past tests make sense to them.

Then the app. It runs until stopped, so tell them to start it in their own terminal:

```bash
.venv/bin/python app.py        # then open http://127.0.0.1:8766
```

Approve or reject on the page. "Copy for your AI" copies a brief as a prompt that asks for a test plan.
`GET http://127.0.0.1:8766/api/briefs` returns the ranked briefs with decisions as JSON for any agent.
For a weekly re-rank while the app is not running, offer a launchd job (macOS) or cron line that runs
`proposer.py <data_dir> --out briefs.json`, and ask first.

## 6. Tell them what you set

In a few lines: where the four files come from, rules or LLM, and the command to start the app.
Mention that the ranking was measured on simulated shops (README, "How we know the ranking is right"),
that the estimate side is a guess with a range, and that nothing runs without their approval.
