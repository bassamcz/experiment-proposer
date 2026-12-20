<p align="center">
  <img src="docs/banner.svg" alt="Experiment Proposer. A person asks for a new experiment for the cart page. The AI picks the one page checkout form, with a guess of 19 extra orders a week, the reason, one more option, and one idea to skip" width="100%">
</p>

<p align="center">
  <b>It reads your past tests and suggests what to test next.</b><br>
  On 10 made-up shops, its top 5 ideas got 69% of the most you could gain. Random order got 31%.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-047857">
  <img alt="Eval: 10 simulated shops, frozen before tuning" src="https://img.shields.io/badge/eval-10%20simulated%20shops%2C%20frozen%20first-047857">
  <img alt="MCP server included" src="https://img.shields.io/badge/MCP-server%20included-71717A">
</p>

<h2 align="center">What it does</h2>

<p align="center"><img src="docs/app/home.png" alt="The list of suggested experiments under the goal, with the first one open and the chat on the right" width="100%"></p>

<p align="center"><b>See what to test next.</b> Your ideas, ranked by what your past tests showed.</p>

<p align="center"><img src="docs/app/advise.png" alt="Advise answers a question about buying without an account: yes, you ran this before, test E03, too close to call, with quotes from the interviews" width="100%"></p>

<p align="center"><b>Ask "did we run this before?"</b> It searches your past tests and documents (agentic RAG), tells you what happened and shows its sources. If it finds nothing, it says so.</p>

<p align="center"><img src="docs/app/propose.png" alt="Propose suggests a free returns line next to the checkout button, with a guess of 40 extra orders a week, the reason, what speaks against it and an Add to the list button" width="100%"></p>

<p align="center"><b>Ask for a new idea.</b> You get one, with the reason and a rough guess of the effect. You decide if it goes on the list.</p>

<p align="center"><i>The shop in the pictures is made up.</i></p>

<h2 align="center">Install it with your AI</h2>

<p align="center">Paste this into Claude Code, Codex, Cursor or any coding agent:</p>

```text
Set up Experiment Proposer for my tests: https://github.com/bassamcz/experiment-proposer (follow INSTALL-WITH-AI.md)
```

<p align="center">Or do it yourself with <a href="https://docs.astral.sh/uv/">uv</a>:</p>

```bash
git clone https://github.com/bassamcz/experiment-proposer.git && cd experiment-proposer
./run.sh                    # installs it and runs the tests
.venv/bin/python app.py     # then open http://127.0.0.1:8766
```

<h2 align="center">What you connect</h2>

<p align="center"><b>Past tests:</b> CSV or GrowthBook.<br>
<b>Ideas:</b> CSV, Asana or Jira.<br>
<b>Documents:</b> files or Confluence.<br>
<b>Database:</b> DuckDB, SQLite, Postgres or CSVs.<br>
<b>AI:</b> Claude Code, or a key for Claude, OpenAI, Gemini or DeepSeek.</p>

<p align="center">It only reads your data. Your AI gets your question, your ideas and whatever it looks up. Keys stay in your Mac's Keychain.</p>

<h2 align="center">Does it work?</h2>

<p align="center"><img src="docs/results.svg" alt="Results on 10 simulated shops: Claude Sonnet 5.5 picks with code estimates 69%, DeepSeek V4.1 Flash 68%, rules 34%, random order 31%" width="100%"></p>

<p align="center">I know which ideas work in each made-up shop, so I can check its picks. The 69% is with Claude Sonnet 5.5.</p>

<p align="center">For "did we run this before?", it found the right test 20 out of 20 times. It never claimed a repeat for the 30 ideas that were new.</p>

<p align="center"><b>Not tested yet:</b> a real team's tests, how good the new ideas are, and live accounts for Postgres, GrowthBook, Asana, Jira and Confluence. In the app, only Claude Code ran with a real account. More in <a href="METHODOLOGY.md">METHODOLOGY.md</a>.</p>

<p align="center">Built by <a href="https://bassam.cz">Bassam</a>. MIT licensed, see <a href="LICENSE">LICENSE</a>.</p>
