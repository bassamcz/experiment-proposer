<p align="center">
  <img src="docs/banner.svg" alt="Experiment Proposer. A person asks for a new experiment for the cart page. The AI picks the one page checkout form, with a guess of 19 extra orders a week, the reason, one more option, and one idea to skip" width="100%">
</p>

<p align="center">
  <b>One place that knows every test you ran, and tells you what to test next.</b><br>
  It reads your past experiments, ideas, documents and database. It ranks what to try, shows how far each idea gets you to your goal, and answers questions in a chat.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3C7712">
  <img alt="Runs on your computer" src="https://img.shields.io/badge/runs-on%20your%20computer-5DB021">
  <img alt="Eval: 16 simulated shops, frozen before tuning" src="https://img.shields.io/badge/eval-16%20simulated%20shops%2C%20frozen%20first-3C7712">
  <img alt="MCP server included" src="https://img.shields.io/badge/MCP-server%20included-717C70">
</p>

<h2 align="center">What it does</h2>

<p align="center"><i>The demo shop below uses the visits and orders of Google's public sample store, which is made up too. We invented its past tests and documents.</i></p>

<p align="center"><img src="docs/app/home.png" alt="The list of suggested experiments under the goal of 2,400 orders a week, with the first one open and the chat on the right" width="100%"></p>
<p align="center"><b>What to test next.</b> Set one goal. Every idea is a step towards it, with a short reason, a guess with its range, and how long the test takes.</p>

<p align="center"><img src="docs/app/chat.png" alt="The chat proposes a new idea that was not in the list, with its source and a guess, and adds it after the person says yes" width="100%"></p>
<p align="center"><b>Ask for a new one.</b> The AI looks through your tests, documents and data, and proposes an idea that is not in the list yet. Say yes and it joins the ranking. The math is done by code, not by the AI.</p>

<p align="center"><img src="docs/app/detail.png" alt="One experiment: a warning with a quote from the strategy document, then the past tests it rests on drawn with their ranges" width="100%"></p>
<p align="center"><b>Every idea has a page.</b> Why it was suggested, the past tests behind it, what it could do for the goal, and how to test it. This one ranks second, but your own strategy document speaks against it. The quote is checked: if it is not in the document, the note is dropped.</p>

<p align="center"><img src="docs/app/sql.png" alt="The chat answers which traffic source buys the most, with the SQL it wrote opened up" width="100%"></p>
<p align="center"><b>It writes the SQL.</b> Ask for a number and it queries your database. Open the step to see the query. It can only run one SELECT at a time, on your tables, and nothing else.</p>

<p align="center"><img src="docs/app/connections.png" alt="The Connections page: files, database, GrowthBook, Asana, Jira, Confluence, the AI that answers, and the command for your own AI" width="100%"></p>
<p align="center"><b>Connect what you have.</b> Decks, docs, PDFs and CSVs. DuckDB, SQLite or Postgres. GrowthBook for past tests, Asana or Jira for ideas, Confluence for strategy and research. All of it is only read.</p>

<h2 align="center">Ask it from your own AI</h2>

<p align="center">The same knowledge works inside your own chat, through MCP. The Connections page shows the exact line for your computer:</p>

```bash
claude mcp add experiments -- /path/to/experiment-proposer/.venv/bin/python /path/to/experiment-proposer/mcp_server.py
```

<p align="center">Then ask Claude Code "what should we test next?" from any project. It can read everything and add ideas to the list; it is told to ask you first. It cannot approve one, and nothing here starts an experiment.</p>

<h2 align="center">Install it with your AI</h2>

<p align="center">Paste this into Claude Code, Cursor, Gemini or any coding agent:</p>

```text
Set up Experiment Proposer for my tests: https://github.com/bassamcz/experiment-proposer (follow INSTALL-WITH-AI.md)
```

<p align="center">It asks where your past results, ideas and documents live, connects them, sets the goal with you and opens the app.</p>

<p align="center">Copies of your data stay on your computer. To answer, the AI you pick is sent your question, the idea list and the rows or passages it looks up.</p>

<h2 align="center">How we know the ranking is right</h2>

<p align="center">We built 16 simulated shops on the weekly traffic of Google's public sample store, <code>thelook_ecommerce</code> (a made-up shop). Each has a hidden true effect for 10 levers (social proof, urgency, checkout friction and so on), 22 past tests drawn with the noise their traffic gives, and a backlog with traps: ideas already tested in other words, and one already live. The shops and the LLM prompt were frozen in the first commit, before any ranking code. The rules were tuned on 6 shops; the 10 below were run once.</p>

<p align="center"><img src="docs/results.svg" alt="Holdout results: Claude Sonnet 5.5 picks with code estimates 69%, DeepSeek V4 Flash 68%, rules 34%, random order 31%" width="100%"></p>

| Holdout, 10 shops | Value of top 5 | Beats rules | Traps set aside | Related tests it cited that really were | 80% range holds the truth |
|---|---|---|---|---|---|
| Random order | 31% | | | | |
| Biggest page first (past tests ignored) | 35% | | 0 of 30 | | |
| Rules (same page, pooled) | 34% | | 0 of 30 | 10% | 62% |
| DeepSeek V4 Flash picks, code estimates | 68% | 8 of 10 shops | 17 of 30 | 73% | 80% |
| Claude Sonnet 5.5 picks, code estimates | 69% | 9 of 10 shops | 27 of 30 | 74% | 81% |
| Claude Sonnet 5.5 estimates itself | 66% | 9 of 10 shops | 27 of 30 | 74% | 65% |

<p align="center">The gain is reading meaning. "Let people pay without registering" and "Guest checkout without account creation" share one word; the models matched them, the rules could not.<br>
Let the model pick the evidence, not do the math. Its own ranges held the truth 65% of the time when they claimed 80%; the code's held it 81%.<br>
No model cited a test that does not exist. Sonnet set aside 4 real ideas as duplicates; DeepSeek set aside none, but missed 13 traps.<br>
The worst shop still went badly: Sonnet's top 5 there held 20% of the best value. One shop is noisy; read the per-shop file.<br>
Total LLM spend for the eval: $0.58 (Sonnet $0.43 at list price, DeepSeek at most $0.15). Every reply is cached, so it re-runs for free.</p>

<p align="center">What this does not show: the effects are simulated, one effect per lever, no seasonality. The prompt tells the model that ideas pulling the same lever move together, which is the rule these shops were built on; a real shop may not follow it. The same person wrote the idea titles and the rules. The rules do no better than ranking by page size. It was not tried on a real team's tests. The check against documents and the chat answers are not part of this eval. How it was built and scored: <a href="METHODOLOGY.md">METHODOLOGY.md</a>.</p>

<h2 align="center">What was tested, and what was not</h2>

| Part | State |
|---|---|
| Ranking | Scored on 10 simulated shops, table above |
| Chat with Claude Code, including adding an idea | Run live in a browser on the demo shop |
| Your own files | Uploaded in a browser and ranked live by Claude Code, with one broken file among them. The files were another simulated shop |
| Chat with the Anthropic API or DeepSeek | Only with a pretend model. DeepSeek with tools was never tried |
| Databases | DuckDB, SQLite and a CSV folder tested. Postgres uses DuckDB's own connector and was not tried |
| GrowthBook, Asana, Jira, Confluence | Only against a pretend server built from their public API docs, never a live account |
| Files | A .pptx, a PDF and markdown, and a minimal .docx. Scanned PDFs have no text to read |
| MCP server | Answers the protocol in a test, and the app's own chat uses it through Claude Code. Not tried in Cursor or Claude Desktop |

<h2 align="center">Run it</h2>

<p align="center">You need <a href="https://docs.astral.sh/uv/">uv</a>. No API key: the demo ranking, three starter answers and the eval are saved in the repo. To ask your own questions, have Claude Code on the computer or set an API key.</p>

```bash
git clone https://github.com/bassamcz/experiment-proposer.git
cd experiment-proposer
./run.sh                    # tests and the eval, prints every number above
.venv/bin/python app.py     # the app on http://127.0.0.1:8766
```

<p align="center">Built by <a href="https://bassam.cz">Bassam</a>. MIT licensed, see <a href="LICENSE">LICENSE</a>.</p>
