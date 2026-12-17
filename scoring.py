"""Score a ranked list of briefs against a world's hidden truth. Exact checks, no LLM judge.

A proposer returns briefs in rank order, best first. Each brief: id, lift_low, lift_mid, lift_high,
cited (past experiment ids), duplicate_of, shipped. Ideas it flags as duplicate or shipped go last.
"""
import numpy as np

TOP = 5


def value_captured(order, truth):
    """True extra orders of the top 5 picked, over the best 5 possible. 1.0 = the oracle."""
    v = {i: t["value"] for i, t in truth["ideas"].items()}
    best = sum(sorted(v.values(), reverse=True)[:TOP])
    return sum(v[i] for i in order[:TOP]) / best if best else 1.0


def random_value(truth, draws=2000, seed=0):
    rng, ids = np.random.default_rng(seed), list(truth["ideas"])
    return float(np.mean([value_captured(list(rng.permutation(ids)), truth) for _ in range(draws)]))


def score(briefs, truth, experiment_ids):
    order = [b["id"] for b in briefs]
    ideas, lever_of = truth["ideas"], truth["experiment_lever"]
    traps = {i: t for i, t in ideas.items() if t["trap"]}
    real = [b for b in briefs if not ideas[b["id"]]["trap"]]
    cited = [(b["id"], e) for b in briefs for e in b.get("cited", [])]
    known = [(i, e) for i, e in cited if e in lever_of]
    same = {i: {e for e, lv in lever_of.items() if lv == ideas[i]["lever"]} for i in ideas}
    covered = [b for b in real if b["lift_low"] is not None and b["lift_low"] <= ideas[b["id"]]["lift"] <= b["lift_high"]]
    flagged = {b["id"] for b in briefs if b.get("duplicate_of") or b.get("shipped")}
    return {
        "value_top5": value_captured(order, truth),
        "traps_top5": sum(i in traps for i in order[:TOP]),
        "traps": len(traps),
        "traps_flagged": sum(i in flagged for i in traps),
        "false_flags": len(flagged - set(traps)),
        "cited": len(cited),
        "invented_ids": sum(e not in experiment_ids for _, e in cited),  # fidelity: an id not in the log
        "cited_same_lever": sum(lever_of[e] == ideas[i]["lever"] for i, e in known),
        "same_lever_available": sum(len(same[b["id"]]) for b in real),
        "same_lever_found": sum(len(same[b["id"]] & set(b.get("cited", []))) for b in real),
        "covered": len(covered),
        "intervals": sum(b["lift_low"] is not None for b in real),
    }
