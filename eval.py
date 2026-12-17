"""Score every proposer on the frozen worlds.

  python eval.py tune            the worlds thresholds were picked on
  python eval.py holdout         the worlds nothing was tuned on

Runs offline: LLM replies come from results/llm_cache.json (LIVE=1 fills gaps through the API).
Prints the numbers and writes results/<split>.json.
"""
import json
import os
import statistics
import sys

import evidence
import llm
import proposer
import scoring
import worlds

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = [("deepseek", "deepseek-flash"), ("anthropic", "claude-sonnet-5-5")]


def run_world(d, truth):
    w = evidence.load(d)
    ids = set(w["experiments"].id)
    out = {"world": w["name"], "random": scoring.random_value(truth),
           "snr": snr(w, truth)}
    rows = {"reach only": proposer.by_reach(w), "rules": proposer.briefs(w, proposer.judge_rules(w))}
    for provider, model in MODELS:
        llm.PROVIDER, llm.MODEL = provider, model
        j = proposer.judge_llm(w)
        if j is not None:
            rows[f"{model} + code math"] = proposer.briefs(w, j)
            rows[f"{model} direct"] = proposer.briefs(w, j, direct=True)
    out["scores"] = {k: scoring.score(v, truth, ids) for k, v in rows.items()}
    out["top5"] = {k: [b["id"] for b in v[:5]] for k, v in rows.items()}
    return out


def snr(w, truth):
    """Spread of true lever effects over the median noise of one past test: near 1 means one test says little."""
    spread = statistics.pstdev(truth["lever_effect"].values())
    return spread / float(w["experiments"].se.median())


def total(results, key):
    names = list(results[0]["scores"])
    return {n: sum(r["scores"][n][key] for r in results if n in r["scores"]) for n in names}


def report(split, results):
    names = list(results[0]["scores"])
    print(f"\n== {split}: {len(results)} worlds, {sum(len(r['top5']['rules']) for r in results) // 5 * 5} picks ==")
    print(f"signal to noise (lever spread / one test's noise), median {statistics.median(r['snr'] for r in results):.2f}")
    v = lambda n: [r["scores"][n]["value_top5"] for r in results if n in r["scores"]]
    print(f"{'proposer':34} value of top 5   worst world   beats rules   traps in top 5   traps flagged   false flags"
          f"   cited same lever   same-lever tests found   invented ids   80% range covers truth")
    rand = [r["random"] for r in results]
    print(f"{'random order':34} {statistics.mean(rand):6.0%}          {min(rand):6.0%}")
    for n in names:
        s = {k: sum(r["scores"][n][k] for r in results if n in r["scores"]) for k in results[0]["scores"][n]}
        beats = sum(r["scores"][n]["value_top5"] > r["scores"]["rules"]["value_top5"] for r in results if n in r["scores"])
        ties = sum(r["scores"][n]["value_top5"] == r["scores"]["rules"]["value_top5"] for r in results if n in r["scores"])
        cov = f"{s['covered']}/{s['intervals']}" if s["intervals"] else "-"
        print(f"{n:34} {statistics.mean(v(n)):6.0%}          {min(v(n)):6.0%}       {beats:2} ({ties} tie)"
              f"      {s['traps_top5']:2}               {s['traps_flagged']:2}/{s['traps']:<2}          {s['false_flags']:3}"
              f"           {s['cited_same_lever']:3}/{s['cited']:<3}           {s['same_lever_found']:3}/{s['same_lever_available']:<3}"
              f"                {s['invented_ids']:3}          {cov}")


def main():
    truth = worlds.load_truth()
    for split in sys.argv[1:] or ["tune"]:
        res = [run_world(d, truth[os.path.basename(d)]) for d in worlds.world_dirs(split)]
        report(split, res)
        os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
        json.dump(res, open(os.path.join(HERE, "results", f"{split}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
