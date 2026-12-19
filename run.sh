#!/usr/bin/env bash
# One command from a fresh clone: environment, tests, the eval on both splits, the results chart.
# No API key needed: LLM replies are read from results/llm_cache.json. LIVE=1 calls the API for missing ones.
# Needs uv (https://docs.astral.sh/uv/); it fetches Python 3.12 if you do not have it.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONWARNINGS=ignore::DeprecationWarning
[ -d .venv ] || uv venv -q -p 3.12 .venv
uv pip install -q -p .venv/bin/python -r requirements.txt
.venv/bin/python -m pytest -q tests
.venv/bin/python eval.py tune holdout
.venv/bin/python advise_eval.py score holdout                      # the kept answers, no AI call
.venv/bin/python report.py                                         # docs/results.svg
