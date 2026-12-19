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

<p align="center"><img src="docs/app/advise.png" alt="Advise answers a question about buying without an account: yes, you ran this before, test E03, too close to call, with quotes from the interviews" width="100%"></p>
<p align="center"><b>3. Advise: did we run this before?</b> Describe an idea in your own words. It searches your past tests, ideas, releases and documents (agentic RAG), then says what happened, what it thinks and how sure it is. The app checks that every test and quote it names exists. With nothing to go on, it gives no opinion.</p>

<p align="center"><img src="docs/app/propose.png" alt="Propose suggests a free returns line next to the checkout button, with a guess of 23 extra orders a week, the reason, what speaks against it and an Add to the list button" width="100%"></p>
<p align="center"><b>4. Propose: give me something new.</b> Start from a page, a goal or nothing. It suggests one experiment, says how it differs from what you already have, and what it rests on. The size is worked out by code, not by the AI. It joins the list only if you say so.</p>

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
.venv/bin/python app.py advise "let people buy without an account"
.venv/bin/python app.py propose cart
```

<h2 align="center">What it reads</h2>

<p align="center">Past tests from a CSV or GrowthBook. Ideas from a CSV, Asana or Jira. Documents from files or Confluence. DuckDB, SQLite, Postgres or a folder of CSVs as the database.<br>
It only reads. Copies stay on your computer. Your AI is sent your question, the idea list and whatever it looks up.<br>
A key is saved in your Mac's Keychain, never in a file.</p>

<h2 align="center">Is the ranking any good?</h2>

<p align="center"><img src="docs/results.svg" alt="Results on 10 simulated shops: Claude Sonnet 5.5 picks with code estimates 69%, DeepSeek V4.1 Flash 68%, rules 34%, random order 31%" width="100%"></p>
<p align="center">We built simulated shops where the true effect of every idea is known. With Claude Sonnet 5.5 picking the related tests, the top 5 held 69% of the best possible value. Random order got 31%. The worst shop got 20%. The 69% belongs to that model only. OpenAI, Gemini and Claude Code were not scored.</p>

<h2 align="center">Does Advise find the right test?</h2>

<p align="center">We wrote 80 questions and the scoring before building it, and kept 50 for one final run in 10 simulated shops. Claude Code (Claude Sonnet 5.5) found the right past test for all 20 reworded ideas. Searching by shared words put it first for 1 of 20. It never claimed a repeat for the 30 ideas that were not one, and no test it cited was made up. For 8 of 10 unknown topics it said that nothing was found, for 2 it named tests that are only loosely close.<br>
The shops have 22 tests each and no documents. A real log is longer and messier. Propose was not scored.</p>

<p align="center"><b>Tested in the app with a real account:</b> Claude Code. The keys for Claude, OpenAI, Gemini and DeepSeek only ran against pretend providers.<br><b>Not tested:</b> a real team's experiments, and live GrowthBook, Asana, Jira, Confluence or Postgres accounts. The full list and the method are in <a href="METHODOLOGY.md">METHODOLOGY.md</a>.</p>

<p align="center">Built by <a href="https://bassam.cz">Bassam</a>. MIT licensed, see <a href="LICENSE">LICENSE</a>.</p>
