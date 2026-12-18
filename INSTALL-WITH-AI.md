# Install Experiment Proposer (instructions for your AI agent)

You are a coding agent (Claude Code, Cursor, Gemini or similar) setting up Experiment Proposer for the
person you are working with. At the end they have a local app that ranks their A/B test ideas against
one goal, a page per experiment, and a chat that knows their tests, documents and data.

How to work:

- Ask one short question at a time. Offer a sensible default so they can just say yes.
- Do the technical work yourself. Never ask them to edit a file.
- Copies of their data stay on this machine, in `.proposer/` (git ignores it). The AI that answers is
  sent the idea list, past test numbers, and the rows and passages it looks up. Say so before you connect
  anything private, and let them pick the AI.
- Tokens and passwords are secrets. Never ask for one in the chat, never write one to a file, never print
  one. They type it themselves into the Keychain command below, or set the environment variable.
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

1. **What is the one number you want to grow, where is it now, where should it be, and by when?**
   A weekly number. If it is money, also ask what one order is worth.
2. **Where are the past test results?** GrowthBook, a warehouse table, or an export.
3. **Where do ideas wait?** Asana, Jira, a sheet, a doc.
4. **Where are strategy, rules and research written down?** Confluence, decks, PDFs, notes.
5. **Which database may the AI read?** Ask for a login that can only read.
6. **Which AI should answer?** Claude Code on this computer (their own plan, no key), the Anthropic API
   or DeepSeek (needs a key, billed, stops at a budget).

## 3. Connect

Start the app (step 5). The Connections page does all of this; you can also write `proposer.local.yaml`
in this folder (git ignores it):

```yaml
data_dir: ""                     # or a folder with the four CSVs below
documents_dir: /path/to/decks-and-notes
ai: auto                         # claude-code, anthropic, deepseek
sources:
  growthbook: {url: "https://api.growthbook.io", metric: ""}
  asana: {project: "https://app.asana.com/0/1234567890/list"}
  jira: {url: "https://team.atlassian.net", email: "person@example.com", jql: "labels = experiment-idea AND statusCategory != Done"}
  confluence: {url: "https://team.atlassian.net", email: "person@example.com", space: "GROWTH"}
  database:
    target: "postgresql://reader@host/shop"     # or a DuckDB or SQLite file, or a folder of CSV or Parquet files
    queries:                                     # optional: SELECTs that shape their tables into the four below
      reach: "SELECT page AS surface, 'all' AS segment, visits AS weekly_sessions, rate AS conversion FROM db.public.weekly_pages"
```

Tokens: the person can paste them on the Connections page, which puts them in the macOS Keychain. Or
`GROWTHBOOK_API_KEY`, `ASANA_ACCESS_TOKEN` and `ATLASSIAN_API_TOKEN` as environment variables, or in the macOS Keychain.
The person runs this and types the token when asked:

```bash
security add-generic-password -U -s experiment-proposer -a GROWTHBOOK_API_KEY -w
```

Postgres: set `PGPASSWORD` in the environment, never in the address.

Pages: past tests and ideas need to say which page they touch. In GrowthBook, Asana and Jira that is a tag or label
like `page:cart`, and `audience:email` if it was not for everyone. Ideas without one are listed but not ranked.

## 4. No GrowthBook, Asana or Jira? Four CSV files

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
  `experiments.csv` and `ideas.csv` needs a row in `reach.csv`. Pages with past tests can leave it out: their own traffic is used.
- `verdict` is `won`, `lost` or `inconclusive`, as the team called it.
- If their data is in a warehouse, write the SQL that produces these shapes into `queries` above.

## 5. Start it and check it with them

It runs until stopped, so tell them to start it in their own terminal:

```bash
.venv/bin/python app.py        # then open http://127.0.0.1:8766
```

- Red lines at the top name what is missing: a file, a column, a token, a page label. Fix them.
- Set the goal on the first page with them.
- Read the first three suggestions back to them. Do the past tests each one rests on make sense?
- Ask the chat one question whose answer they already know, and compare.

## 6. Connect their own AI chat

```bash
claude mcp add experiments -- "$PWD/.venv/bin/python" "$PWD/mcp_server.py"
```

For Cursor, Claude Desktop and others, the Connections page shows the JSON. It works without the app running.

## 7. Tell them what you set

In a few lines: what is connected, which AI answers and what it is sent, and the command to start the app.
Say that the ranking was measured on simulated shops (README), that every effect shown is a guess with a
range, and that approving only notes a decision: nothing starts on its own.
