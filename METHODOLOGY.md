# Methodology

## What comes from public data and what we simulated

Public data: how many sessions reach each page and how many of them buy. It is Google's sample store, a
fictitious shop, so even this part is not a real business. `build_data.py` reads golden-mayor's
DuckDB copy of `bigquery-public-data.thelook_ecommerce` events, 2025-12-01 to 2026-11-29 (52 weeks), and
writes `data/reach.csv`: weekly sessions and purchase conversion per surface (category listing, item page,
basket) and traffic source. The home page is left out: in thelook only sessions that buy reach it.

Simulated by us: every experiment. thelook holds none, and its conversion is flat (about half of item-page
sessions buy, whatever the source), so no effect can be measured from it. The effects below are drawn
from a fixed random seed. The numbers in this repo say how well a proposer ranks ideas in shops built
this way, not in a real shop.

## The worlds

`worlds.py freeze` wrote 16 shops once, with fixed seeds, in the first commit, before any proposer
existed. Each shop:

- `levers.yaml` lists 10 levers (social proof, urgency, shipping clarity, checkout friction, imagery,
  recommendations, discount framing, navigation, sizing help, interruptions), each with 6 ideas worded
  differently and placed on one surface. The lever is hidden from every proposer.
- Every lever gets a true relative effect on purchase conversion, normal with sd 6%. Every idea adds its
  own normal noise, sd 1.5%. All levers share one distribution, so knowing what usually works in other
  shops does not help; only this shop's history does.
- 22 ideas were tested: 2 to 6 weeks, users split 50/50 from the weekly thelook reach of the surface and
  traffic source, orders drawn binomially, verdict by a two-sided z test at 5%. Winners went into the
  release log.
- The backlog holds the 18 untested ideas plus traps: up to 2 reworded duplicates of past tests that
  did not win, and 1 idea already live under other words (its rewording is in the release log).

Splits: tune (6 shops, seeds 1 to 6) and holdout (10 shops, seeds 101 to 110). Nothing was picked on holdout.

Truth value of a backlog idea: extra orders per week if shipped, `max(0, weekly sessions x conversion x true lift)`.
Traps are worth 0: their question is already answered.

## What a proposer does

Every proposer sees the same four tables (`evidence.pack_text` is the text form) and ranks the backlog.
The evidence side of a brief is always computed by code from the counts: lift and 95% interval per
past test, reach and conversion. A proposer only decides which past tests are related to an idea,
whether the idea was already tested or shipped, and (for the "direct" rows) the lift range itself.

Ranking: ideas that can be tested (a 5% lift shows within 8 weeks at 80% power) by estimated extra
orders per week, then ideas too small to test, then ideas flagged as already tested or already live.
The same ranking code serves every proposer.

- **Random order** and **biggest page first** (weekly orders of the surface, past tests ignored) are reference rows.
- **Rules**: an idea is related to every past test on the same surface, or with enough title words in
  common. The lift estimate is a precision-weighted mean of the related tests, pulled toward zero by a
  normal prior; its 80% range adds idea-to-idea spread. Duplicates and shipped ideas are found by title
  word overlap.
- **LLM, code estimates**: one call per shop reads the evidence pack and returns, per idea, related
  past tests, a duplicate id and a shipped flag. Code then does the same estimate as the rules.
- **LLM estimates itself**: the same reply's own lift range is used instead. Both LLM rows come from one
  call, so they share its reading of the history.

The prompt is in `llm.py`. It was written and committed with the worlds, before any estimator was tuned.

## Scoring (`scoring.py`, exact, no LLM judge)

- Value of the top 5: true extra orders of the first 5 ideas, over the best 5 possible. 1.0 is perfect.
- Traps in the top 5, traps flagged, false flags (a real idea flagged as duplicate or live).
- Cited same lever: of the past tests a proposer cites, how many share the idea's hidden lever.
  Same-lever tests found: of the same-lever tests that exist, how many it cited.
- Invented ids: cited experiment ids that are not in the log.
- 80% range covers truth: share of real ideas whose true lift falls inside the stated 80% range.

## How the rules got their settings (tune only)

`tune.py` searched title-overlap thresholds, surface pooling on or off, the prior's spread and the
idea-to-idea spread. The rule, written before it ran: highest mean value of the top 5 on tune, ties to
fewer false flags, then to coverage nearest 80%. Picked: pool by surface, prior sd 4%, idea spread 4%.
Title overlap alone found no related test at all: the ideas of one lever share almost no words. The full
grid is in `results/tune-grid.txt`.

## Results

`eval.py` prints both splits. Holdout, 10 shops, run once after every proposer was frozen:

| Proposer | Value of top 5 (worst shop) | Traps in top 5 | Traps set aside | False flags | Cited tests on the same lever | Same-lever tests found | 80% range covers truth |
|---|---|---|---|---|---|---|---|
| Random order | 31% (25%) | | | | | | |
| Biggest page first | 35% (4%) | 7 | 0/30 | 0 | | | |
| Rules | 34% (0%) | 9 | 0/30 | 0 | 150/1535 | 104/355 | 112/180 |
| DeepSeek V4.1 Flash, code estimates | 68% (15%) | 2 | 17/30 | 0 | 249/342 | 216/355 | 144/180 |
| DeepSeek V4.1 Flash, own estimates | 60% (19%) | 2 | 17/30 | 0 | 249/342 | 216/355 | 116/180 |
| Claude Sonnet 5.5, code estimates | 69% (20%) | 0 | 27/30 | 4 | 280/377 | 244/355 | 146/180 |
| Claude Sonnet 5.5, own estimates | 66% (20%) | 0 | 27/30 | 4 | 280/377 | 244/355 | 117/180 |

- No proposer cited an experiment id that is not in the log.
- The rules fell from 44% on tune to 34% on holdout: pooling by surface is weak, and its tune score was partly luck.
- Paired by shop, Sonnet with code estimates beats the rules in 9 of 10, DeepSeek in 8 of 10.
- Cross-check: the value of the top 5 recomputed from `results/holdout.json` top-5 ids and `worlds/truth.json`
  alone, without `scoring.py`, gives the same 34%, 68% and 69%.
- Median signal to noise (spread of true lever effects over the noise of one past test): 2.8 on holdout.
- Spend, 2026-12-17: Claude Sonnet 5.5 $0.43, DeepSeek V4.1 Flash $0.05 (prices in `llm.py`: Sonnet at its
  list price of $2 and $10 per million input and output tokens; DeepSeek at its peak price of $0.30 and $1.20). 16 calls each, one per shop, none discarded. Every reply is in `results/llm_cache.json` with its token counts.

## Limits

- The prompt says that ideas pulling the same lever move together, and names three of the ten levers as
  examples. That is how the shops were built. The LLM rows measure how well a model applies that rule
  to differently worded titles; a real shop where effects do not cluster by mechanism would gain less.

- The same person wrote the idea titles and the rules. The titles were written to describe ideas,
  not to beat word overlap, but nobody wrote them blind.
- The effect model is simple: one effect per lever, no interactions, no seasonality, no novelty decay.
  Real shops are messier, and their levers are not a clean list of 10.
- 10 holdout shops is small. Per-shop results are in `results/holdout.json`; read the worst shop, not only the mean.
- thelook's traffic is small (about 2,400 item-page sessions a week), so many past tests are noisy, and
  ideas for a single traffic source are mostly too small to test.
- The eval covers ranking a backlog. New ideas from the chat are not part of it: there is no ground truth for that.
- The scores belong to Claude Sonnet 5.5 and DeepSeek V4.1 Flash, called through their APIs. Claude Code, OpenAI and Gemini get the same
  prompt, but their replies were not scored. A provider can also change the model behind a name.

## Advise and Propose

Both are one AI loop with tools: `search_past` (past tests, ideas and releases by shared words, for several phrasings
at once), `search_documents`, read-only SQL, and one tool to hand in the answer. The AI searches and judges. `recall.py` checks:

- Every id must be in the data, every quote must be in a document word for word, and the free text may not name a
  test that was not handed in, or a percentage that is not in its sources. Otherwise the answer goes back to the AI with the reason.
- The headline ("Yes, you ran this before") follows from which sources were called the same. The AI does not write it.
- Lifts and ranges are printed from the data. With no source there is no opinion, only "nothing was found".
- Propose also refuses a title that shares half its words with a test, idea or release for the same page (a repeat in other words is caught only if the AI sees it in its search), asks how the idea differs from
  the nearest ones, and refuses one whose own past tests point to a loss. It cannot save. A person does, with a button or a y.

A check proves that a source exists. It does not prove that the AI read it right, or that a quote fits.

### The Advise eval (`advise_eval.py`)

`asks.yaml` words each of the 60 ideas the way a colleague might say it, and adds 16 topics no shop had. An AI (Claude) wrote it, with the
idea titles in view. Questions, truth and scoring were committed before Advise existed (`git log -- worlds/asks.json`). Per shop: 2 ideas that were tested
(repeat), 2 that were not but pull the same lever as a test (near), 1 unknown topic (outside). A repeat counts only if the true test is called the
same change. Calling any test or release the same for a near or outside question is a false repeat.

Word search alone, the only search the app had, put the true test first for 0 of 12 tune questions, and 6 of 12 shared no word with it.
So the AI now writes the phrasings. The prompt was changed once, after the first tune run (11 of 12 found, 2 questions without an answer, a stretched "close" for
5 of 6 unknown topics). Then the holdout ran once, on 2026-12-19, through Claude Code, which reported the model claude-sonnet-5-5:

| | Tune, second run | Holdout |
|---|---|---|
| Right past test found | 12/12 | 20/20 |
| Word search alone: right test first | 0/12 | 1/20 |
| False repeats, near | 0/12 | 0/20 |
| False repeats, outside | 0/6 | 0/10 |
| Outside: said that nothing was found | 4/6 | 8/10 |
| "Close" tests that share the hidden lever | 17/25 | 16/28 |
| Answers sent back by the check | 2 | 6 |
| Cited sources that do not exist | 0 | 0 |

All 6 holdout answers that were sent back named real tests in the wrong place, such as a test title given as a document quote. None was invented.
Every answer is in `results/advise.json`, the first tune run in `results/advise-tune-v1.json`. The only later change to `asks.yaml` is the date in its comment.

Checked after the holdout ran, so outside the frozen scoring: when Advise called a listed idea or a release the same change, it was right 14 of 14 times
on holdout. It missed 1 of the 15 that were there.

Read it with care:

- 0 false repeats in 30 still allows a true rate of up to about 1 in 10. 20 of 20 found allows a true rate as low as about 86%.
- The shops have 22 tests each with clear titles, no documents and no near twins among the tests. A real log has all of that.
- Claude wrote the questions and Claude answered them. Other models were not scored.
- What it thinks, how sure it says it is, and everything from Propose were read, not scored. In the app with the sample files it once called a
  "timer on sale items" the same change as a tested "flash sale banner with hours remaining", which is closer to a near miss, and
  once quoted interview lines that had little to do with the question. Asking Propose twice gave the same idea with
  different past tests behind it, so its guess moved from +23 to +35 orders a week.

## The app around the ranking (not part of the eval)

- **Goal.** Share of the goal = best-guess extra orders a week x what one order adds, over what is still missing.
  Guesses of several ideas are never added up, because ideas that pull the same lever overlap.
- **Reach without a reach table.** A page's traffic is the average weekly users of its own past tests, and its
  conversion is their control groups pooled. That is too low if tests ran on part of the traffic.
- **Chance of a clear win.** Normal approximation: the planned weeks, the best-guess lift, a two-sided 5% test.
  A test compares it with 20,000 simulated experiments.
- **Documents.** One AI call says which passages speak for or against an idea. A note is shown only if its quote is
  in the passage it names. That proves the quote, not the reading of it. It does not change the ranking.
- **New ideas from the chat.** The AI picks the related past tests, `size_idea` runs the same math as the ranking.
  Whether ideas invented by the AI are any good was not measured.
- **Setup.** Nothing is ranked, and nothing is sent to an AI, before there are past tests, a database (or a choice to
  go on without one) and an AI that passed the connection test. The test asks for `SELECT <random number> + count(*) FROM
  past_tests` through the same path as the chat. It passes only if the query ran and the answer holds the right number.
- **API keys.** A typed key is tested first and saved in the Mac's Keychain only if it works, under this app's own name. A key
  is sent to its provider's fixed address, also when `ANTHROPIC_BASE_URL` or `OPENAI_BASE_URL` points elsewhere. The default model of each
  provider is set in `llm.py` and can be changed with `models` in `proposer.yaml`. Costs shown before a test
  are estimates (3 characters counted as one token, rounded up). What was used is counted from the tokens the provider reports.
- **Your own agent as the AI.** It gets the same prompt as the API and returns the same JSON. The app checks that every
  idea has a judgement and every cited test exists. How well a given agent does this was not scored.
- **State of the chat.** The line above the chat shows what happened the last time that AI was asked, not a guess.
- **The AI's reason.** The sentence under an idea is the AI's. If the AI's own guess points the other way than the number
  from its related tests, the sentence is left out and only the tests are shown.
- **Sample files.** `samples/` is one simulated shop, documents written to fit it, and thelook_ecommerce added up per
  week (`build_sample_db.py`). The app never loads them by itself.

## What was run, and what was not

| Part | State |
|---|---|
| Advise and Propose | Run live with Claude Code in the app and in the terminal, with the sample files. With an API key only one scripted Advise conversation was tested, no real model |
| Setup, ranking and chat with Claude Code | Run live in a browser, from an empty start, with the sample files |
| Claude, OpenAI, Gemini and DeepSeek keys in the app | Only against pretend providers on this computer, built from the official docs: a good key, a wrong key, no credit, no network. The four real servers were only asked once each with a made-up key, and refused it as expected. Never with a real key. The scores above used real Claude and DeepSeek keys, but only for the ranking prompt, without tools |
| Codex, Antigravity and other agents | No button for them. They use the line for AI agents. Tried with Claude as the agent only |
| Another agent as the AI (`app.py rank`) | Followed once by an agent from a fresh clone, with the sample files. Two unclear lines in the guide were fixed after that |
| Databases | DuckDB, SQLite and a CSV folder tested. Postgres uses DuckDB's own connector and was not tried |
| GrowthBook, Asana, Jira, Confluence | Only against a pretend server built from their public API docs, never a live account |
| Files | A .pptx, a PDF and markdown, and a minimal .docx. Scanned PDFs have no text to read |
| MCP server | Answers the protocol in a test, and the app's own chat uses it through Claude Code. Not tried in Cursor or Claude Desktop |
