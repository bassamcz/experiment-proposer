# Install Experiment Proposer (instructions for your AI agent)

You are a coding agent (Claude Code, Codex, Cursor, Antigravity or similar) setting this up for the person you work with. The app
needs three things before it ranks anything: **past experiments, a database, an AI**. You ask for them, connect them,
check each one, and open the app ready to use.

How to work:

- Ask one short question at a time. Offer a default so they can just say yes.
- Do the technical work yourself. Never ask them to edit a file.
- Never invent data to get past a step. If something is missing, say so.
- Copies of their data stay on this machine, in `.proposer/` (git ignores it). The AI that answers is sent the idea list,
  past test numbers, and the rows and passages it looks up. Say so before you connect anything private.
- Never ask for a token or password in the chat, never write one to a file, never print one. See step 4.

## 1. Install

If this file is already on their computer, the app is too: go to its folder, skip the clone and run `./run.sh`.

```bash
git clone https://github.com/bassamcz/experiment-proposer.git && cd experiment-proposer
./run.sh
```

It needs [uv](https://docs.astral.sh/uv/) (install it if it is missing). All tests must pass before you go on. It also runs the eval again, which may rewrite files in `results/`.

## 2. Ask for the three things

1. **Where are your past test results?** A spreadsheet or export, GrowthBook, or tables in a database. Ask for ideas they
   have not tested yet too (a list, Asana or Jira), and where strategy and research are written down (files or Confluence).
2. **Which database may the AI read?** Ask for a login that can only read (a file is always opened read-only). If they have none, the app works without it,
   but the AI cannot look up numbers.
3. **Which AI should rank the ideas and answer?** Do not pick a paid one without their yes.
   - Claude Code, if it is signed in on this computer: their own plan, no key. Suggest this first.
   - You, or another agent they already use: no key. Suggest this if there is no Claude Code. You rank the ideas, and they ask you instead of the chat on the page. See "Be the AI yourself" in step 4.
   - An API key for Claude, OpenAI, Gemini or DeepSeek: billed by that provider. They pick the provider, the app picks the model. A test and the first ranking usually cost under 20 cents. The app stops
     at $2 for the chat and $2 for ranking, unless changed.

## 3. Connect them

Files: turn their export into the CSVs of step 5 and put them, with any decks, PDFs and notes, into `.proposer/files/`.

Everything else goes into `proposer.local.yaml` in this folder (git ignores it). Keep only the lines they need:

```yaml
ai: claude-code                  # or own-agent if you are the AI, or an API: anthropic (Claude), openai, gemini, deepseek
skip_database: false             # true only if they have no database
documents_dir: /path/to/decks-and-notes
sources:
  database:
    target: "postgresql://reader@host/shop"     # or a DuckDB or SQLite file, or a folder of CSV or Parquet files
    queries:                                     # optional: SELECTs that shape their tables into those of step 5
      experiments: "SELECT ... FROM db.public.ab_results"
  growthbook: {url: "https://api.growthbook.io", metric: ""}
  asana: {project: "https://app.asana.com/0/1234567890/list"}
  jira: {url: "https://team.atlassian.net", email: "person@example.com", jql: "labels = experiment-idea AND statusCategory != Done"}
  confluence: {url: "https://team.atlassian.net", email: "person@example.com", space: "GROWTH"}
```

In GrowthBook, Asana and Jira, a tag like `page:cart` says which page a test or idea touches, and `audience:email` who saw it.

## 4. Tokens and passwords

The person types them, not you. On a Mac they run this and paste the token when asked:

```bash
security add-generic-password -U -s experiment-proposer -a GROWTHBOOK_API_KEY -w
```

The other names are `ASANA_ACCESS_TOKEN`, `ATLASSIAN_API_TOKEN` (Jira and Confluence), `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`,
`GEMINI_API_KEY` and `DEEPSEEK_API_KEY`. They can also paste them on the Connections page. An AI key is tested there first, and saved only if it
works. It can be removed there too. Not on a Mac: set them as environment variables. Postgres: `PGPASSWORD` in the environment, never in the address.

### Be the AI yourself

Use this when the person wants you, not Claude Code or an API key, to link their ideas to their past tests. Past tests and
the database step must be done first, and `proposer.local.yaml` must say `ai: own-agent`.

```bash
.venv/bin/python app.py rank > .proposer/task.txt
```

Read the task and judge every idea yourself, from their past tests only. Do not write a script that guesses by matching
words: that is the weak way this replaces. The app uses which past tests you link,
and which ideas you call duplicates or already live. It works out the numbers itself. Save your answer, a JSON list with one object per idea, and send it in:

```bash
.venv/bin/python app.py rank .proposer/answers.json
```

It says what is wrong, or `"setup_finished": true`. Do it again when they add ideas or tests: the app tells them to ask you.
If you use the MCP server, the tool `rank_ideas` does the same. Then they ask you their questions: you have the same
tools as the chat once the server of step 7 is added.

## 5. The CSV files

Their export will have other column names and words. Write new files with the columns below and leave their originals alone.
Only `experiments.csv` is a must. No ids: number the rows (`E01`, `I01`). If you do not know which side was the old version
("A" or "B"), ask. Getting that wrong turns every win into a loss.

`experiments.csv`, one row per finished test:

| id | title | surface | segment | start | end | users_control | users_variant | orders_control | orders_variant | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Guest checkout without account creation | cart | all | 2026-01-25 | 2026-02-22 | 3658 | 3658 | 2428 | 2493 | inconclusive |

`ideas.csv`, the backlog: `id, title, surface, segment`.

`shipped.csv`, the release log, optional: `date, change` (free text).

`reach.csv`, optional, one row per surface and segment: `surface, segment, weekly_sessions, conversion`
(sessions that reach that page in a normal week, and the share of them that convert).

- `surface` is a page type in their words (for example cart, product, listing). Use the same words in all files.
- `segment` is `all` (everyone) or an audience (for example a traffic source).
- An idea needs visits and conversion for its surface and segment. They come from the past tests there, else from
  `reach.csv`: average weekly sessions over a recent normal period, and orders divided by sessions. Without either, the idea is set aside.
- `verdict` is `won` (the new version was better), `lost` or `inconclusive`, as the team called it.
- If their data is in a warehouse, write the SQL that produces these shapes into `queries` in step 3.

File names do not matter, the columns do. `samples/` holds simulated examples. Never load them as the person's own data.

## 6. Check it

```bash
.venv/bin/python app.py check
```

It reads every source, asks the AI one real question it can only answer from the data, and ranks once. Each line says `ok`,
`MISSING` or `PROBLEM`. A `note` lists ideas that could not be ranked and why: tell the person. Fix what it names and run it again until it ends with `Ready. Start the app.`
With a paid API this costs a few cents each time, so ask before you run it.

## 7. Open it

The app runs until it is stopped, so the person starts it in their own terminal:

```bash
.venv/bin/python app.py        # then open http://127.0.0.1:8766
```

- The line above the chat must say the AI is connected, or that their own agent ranks here.
- Set the goal on the first page with them: the one number to grow, where it is now, where it should be, and by when.
- Read the first three suggestions to them. Do the past tests behind each one make sense?
- Press **Advise** above the chat and describe, in other words, a test they know they ran. It must find that test.
- Press **Propose** for one new idea. It joins the list only when they press the button.

Optional, the same tools inside their own AI chat (other agents: see the Connections page):

```bash
claude mcp add experiments -- "$PWD/.venv/bin/python" "$PWD/mcp_server.py"
```

Through it you can do both jobs yourself. "Did we run this before?": `search_past` with several phrasings, then `advise`. "Something new":
`run_sql` on `past_tests`, `search_past`, then `propose`. Both tools refuse sources that do not exist. Show the person what they return, and
call `save_idea` only after a yes. In the terminal: `app.py advise "their idea"` and `app.py propose cart` (these need an AI connected in the app).

## 8. Tell them what you set

In a few lines: what is connected, which AI answers and what it is sent, and the command to start the app. Say that every
effect shown is a guess with a range, that the ranking was only measured on simulated shops, and that approving only notes
a decision: nothing starts on its own.
