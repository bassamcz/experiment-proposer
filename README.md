<p align="center">
  <img src="docs/banner.svg" alt="Experiment Proposer. A person asks for a new experiment for the cart page. The AI picks the one page checkout form, with a guess of 19 extra orders a week, the reason, one more option, and one idea to skip" width="100%">
</p>

<p align="center">
  <b>One place that knows every test you ran, and tells you what to test next.</b><br>
  Connect your past experiments, your database and your AI. Then ask.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3C7712">
  <img alt="Runs on your computer" src="https://img.shields.io/badge/runs-on%20your%20computer-5DB021">
  <img alt="Eval: 16 simulated shops, frozen before tuning" src="https://img.shields.io/badge/eval-16%20simulated%20shops%2C%20frozen%20first-3C7712">
  <img alt="MCP server included" src="https://img.shields.io/badge/MCP-server%20included-717C70">
</p>

<h2 align="center">How it works</h2>

<p align="center"><img src="docs/app/setup.png" alt="The first start: one line to give to your AI agent, and below it the three steps to do it by hand" width="100%"></p>
<p align="center"><b>1. Connect three things.</b> Your past experiments, your database and your AI. Give one line to your AI agent and it does all of it, or do it on the page. The AI counts as connected only after it answered a test question from your data.</p>

<p align="center"><img src="docs/app/ai.png" alt="The AI step: Claude Code was found on this computer, with one Connect button, and a link to use an API key instead" width="80%"></p>
<p align="center"><b>Pick a provider, never a model.</b> Claude Code connects with one click if you are signed in. Any other agent can rank for you. Or paste a key for Claude, OpenAI, Gemini or DeepSeek: you see the cost first, and there is a spending cap.</p>

<p align="center"><img src="docs/app/home.png" alt="The list of suggested experiments under the goal, with the first one open and the chat on the right" width="100%"></p>
<p align="center"><b>2. See what to test next.</b> Your ideas, ranked by what your own tests taught you. Each has a reason, a guess with its range, and how long the test takes.</p>

<p align="center"><img src="docs/app/chat.png" alt="The chat picks an experiment for the cart page with the reason, the guess and what speaks against it, then proposes one that is not in the list yet" width="100%"></p>
<p align="center"><b>3. Ask for more.</b> Ask for a new experiment or a number. It reads your tests and documents and writes the SQL. Say yes to a new idea and it joins the list. The math is done by code, not by the AI.</p>

<p align="center"><img src="docs/app/detail.png" alt="One experiment with a warning quoted from the strategy document and the past tests behind it" width="100%"></p>
<p align="center"><b>Every idea has a page.</b> Why it was suggested, what it could do for your goal, and how to test it. Here your own strategy speaks against the idea.</p>

<p align="center"><i>The pictures show the files in <a href="samples">samples</a>. They are simulated, and the app never loads them by itself.</i></p>

<h2 align="center">Install it with your AI</h2>

<p align="center">Paste this into Claude Code, Codex, Cursor, Antigravity or any coding agent. It asks you for the three things, connects and checks each one, and opens the app.</p>

```text
Set up Experiment Proposer for my tests: https://github.com/bassamcz/experiment-proposer (follow INSTALL-WITH-AI.md)
```

<p align="center">Or do it yourself. You need <a href="https://docs.astral.sh/uv/">uv</a>.</p>

```bash
git clone https://github.com/bassamcz/experiment-proposer.git && cd experiment-proposer
./run.sh                    # installs it, runs the tests and the eval
.venv/bin/python app.py     # then open http://127.0.0.1:8766
```

<h2 align="center">What it reads</h2>

<p align="center">Past tests from a CSV or GrowthBook. Ideas from a CSV, Asana or Jira. Documents from files or Confluence. DuckDB, SQLite, Postgres or a folder of CSVs as the database.<br>
It only reads. Copies stay on your computer. Your AI is sent your question, the idea list and whatever it looks up.<br>
A key is saved in your Mac's Keychain, never in a file.</p>

<h2 align="center">Is the ranking any good?</h2>

<p align="center"><img src="docs/results.svg" alt="Results on 10 simulated shops: Claude Sonnet 5.5 picks with code estimates 69%, DeepSeek V4.1 Flash 68%, rules 34%, random order 31%" width="100%"></p>
<p align="center">We built simulated shops where the true effect of every idea is known. With Claude Sonnet 5.5 picking the related tests, the top 5 held 69% of the best possible value. Random order got 31%. The worst shop got 20%. The 69% belongs to that model only. OpenAI, Gemini and Claude Code were not scored.</p>

<p align="center"><b>Tested in the app with a real account:</b> Claude Code. The keys for Claude, OpenAI, Gemini and DeepSeek only ran against pretend providers.<br><b>Not tested:</b> a real team's experiments, and live GrowthBook, Asana, Jira, Confluence or Postgres accounts. The full list and the method are in <a href="METHODOLOGY.md">METHODOLOGY.md</a>.</p>

<p align="center">Built by <a href="https://bassam.cz">Bassam</a>. MIT licensed, see <a href="LICENSE">LICENSE</a>.</p>
