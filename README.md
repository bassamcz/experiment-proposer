<p align="center">
  <img src="docs/banner.svg" alt="Experiment Proposer: a backlog of test ideas flowing into one brief, with measured evidence on the left, an estimate on the right, and Approve and Reject buttons" width="100%">
</p>

<p align="center">
  <b>Every week it reads your past A/B test results and ranks your backlog into briefs you approve or reject.</b><br>
  Each brief keeps what was measured apart from what is a guess. Nothing runs until you say yes.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3C7712">
  <img alt="Judge tested on Claude Sonnet 5.5 and DeepSeek V4 Flash" src="https://img.shields.io/badge/judge-Claude%20Sonnet%205.5%20%7C%20DeepSeek%20V4%20Flash-5DB021">
  <img alt="Eval: 16 simulated shops, frozen before tuning" src="https://img.shields.io/badge/eval-16%20simulated%20shops%2C%20frozen%20first-3C7712">
  <img alt="Reach from thelook_ecommerce" src="https://img.shields.io/badge/reach-thelook__ecommerce-717C70">
</p>

<h2 align="center">What it does</h2>

<p align="center"><i>The demo shop below is simulated: its traffic is real public data, its test results are planted. See "How we know the ranking is right".</i></p>

<p align="center"><img src="docs/app/briefs-top.png" alt="The page header: 15 ideas ranked, 1 approved, 1 rejected, 6 set aside" width="100%"></p>
<p align="center"><b>This week's briefs.</b> How many ideas were ranked, what you decided, and what was set aside.<br><sub>For your AI: <code>GET /api/briefs</code> returns the same list as JSON.</sub></p>

<p align="center"><img src="docs/app/brief-open.png" alt="One brief: evidence in a blue box with reach, conversion and two past tests; the estimate in a dashed amber box with the lift range and extra orders a week" width="100%"></p>
<p align="center"><b>One brief, two sides.</b> Blue is measured: reach, conversion and the past tests it rests on, with their 95% intervals. Amber is the guess: a lift range, extra orders a week, and how long a test would take.<br><sub>For your AI: every evidence number is computed from your CSVs by code. The model only says which past tests are related.</sub></p>

<p align="center"><img src="docs/app/backlog-rest.png" alt="The rest of the backlog with approve and reject buttons, then ideas set aside as already tested, already live or too small to test" width="100%"></p>
<p align="center"><b>The rest, and what it set aside.</b> Ideas already tested under other words, already live, or too small to test in 8 weeks drop to the bottom with the reason.<br><sub>For your AI: <code>duplicate_of</code>, <code>shipped</code> and <code>testable</code> on each brief.</sub></p>

<p align="center"><img src="docs/app/your-ai.png" alt="The text the Copy for your AI button copies: the idea, its evidence, the estimate marked as a guess, and a request for a test plan" width="100%"></p>
<p align="center"><b>Hand it to your AI.</b> One button copies a brief as a prompt for a test plan, with the estimate marked as a guess.<br><sub>For your AI: <code>POST /api/decide</code> records approve or reject. Nothing starts an experiment.</sub></p>

<h2 align="center">Install it with your AI</h2>

<p align="center">Paste this into Claude Code, Cursor, Gemini or any coding agent:</p>

```text
Set up Experiment Proposer for my tests: https://github.com/bassamcz/experiment-proposer (follow INSTALL-WITH-AI.md)
```

<p align="center">It asks where your past results, your idea backlog and your release notes live, shapes them into four CSV files, ranks them once with you, and starts the page. It ranks ideas you already have; it does not invent new ones.</p>

<h2 align="center">How we know the ranking is right</h2>

<p align="center">We built 16 simulated shops on the real weekly traffic of Google's public <code>thelook_ecommerce</code> store. Each has a hidden true effect for 10 levers (social proof, urgency, checkout friction and so on), 22 past tests drawn with the noise their traffic gives, and a backlog with traps: ideas already tested in other words, and one already live. The shops and the LLM prompt were frozen in the first commit, before any ranking code. The rules were tuned on 6 shops; the 10 below were run once.</p>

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

<p align="center">What this does not show: the effects are simulated, one effect per lever, no seasonality. The prompt tells the model that ideas pulling the same lever move together, which is the rule these shops were built on; a real shop may not follow it. The same person wrote the idea titles and the rules. The rules do no better than ranking by page size. It was not tried on a real team's tests. How it was built and scored: <a href="METHODOLOGY.md">METHODOLOGY.md</a>.</p>

<h2 align="center">Run it</h2>

<p align="center">You need <a href="https://docs.astral.sh/uv/">uv</a>. No API key: the model replies for the demo and the eval are cached in the repo.</p>

```bash
git clone https://github.com/bassamcz/experiment-proposer.git
cd experiment-proposer
./run.sh                    # tests and the eval, prints every number above
.venv/bin/python app.py     # the demo page on http://127.0.0.1:8766
```

<p align="center">Built by <a href="https://bassam.cz">Bassam</a>. MIT licensed, see <a href="LICENSE">LICENSE</a>.</p>
