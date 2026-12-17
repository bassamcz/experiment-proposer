"""Simulated experiment histories on real thelook reach. Written once with fixed seeds, before any proposer.

  python worlds.py freeze     writes worlds/<split>-NN/{experiments,ideas,shipped,reach}.csv and worlds/truth.json

Each world is one shop with its own hidden truth:
  - every lever in levers.yaml gets a true relative effect on purchase conversion, N(0, LEVER_SD)
  - every idea gets its lever's effect plus its own N(0, IDEA_SD)
  - 22 ideas were tested in the past: users split 50/50 over the real weekly reach of their surface and
    segment, orders drawn binomially, verdict from a two-sided z test at 5%. Winners are in the release log.
  - the backlog holds 18 untested ideas plus traps: 2 reworded duplicates of past tests that did not win,
    and 1 idea already shipped under other words (its rewording is in the release log).
Truth value of a backlog idea: extra orders per week if shipped, max(0, reach x conversion x lift).
Traps are worth 0: the question is already answered.
"""
import json
import os
import sys

import numpy as np
import pandas as pd
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
WORLDS = os.path.join(HERE, "worlds")
SPLITS = {"tune": range(1, 7), "holdout": range(101, 111)}  # seeds; different seeds, never mixed
LEVER_SD, IDEA_SD = 0.06, 0.015
N_TESTED, N_BACKLOG = 22, 18
SEGMENTS = (["all"] * 7) + ["Email", "Adwords", "Facebook"]  # draw: 70% site-wide


def levers():
    return yaml.safe_load(open(os.path.join(HERE, "levers.yaml")))


def reach():
    return pd.read_csv(os.path.join(HERE, "data", "reach.csv")).set_index(["surface", "segment"])


def make(seed):
    rng = np.random.default_rng(seed)
    lev, rc = levers(), reach()
    effect = {k: float(rng.normal(0, LEVER_SD)) for k in lev}
    pool = [dict(i, lever=k) for k, ideas in lev.items() for i in ideas]
    order = rng.permutation(len(pool))
    picked = [pool[j] for j in order[:N_TESTED + N_BACKLOG]]
    spare = [pool[j] for j in order[N_TESTED + N_BACKLOG:] if "alt" in pool[j]]
    for i in picked:
        i["segment"] = str(rng.choice(SEGMENTS))
        i["lift"] = effect[i["lever"]] + float(rng.normal(0, IDEA_SD))
    tested, backlog = picked[:N_TESTED], picked[N_TESTED:]

    exps, shipped, day = [], [], pd.Timestamp("2026-01-05")
    for n, i in enumerate(tested, 1):
        r = rc.loc[(i["surface"], i["segment"])]
        weeks = int(rng.integers(2, 7))
        users = int(r.weekly_sessions * weeks / 2)
        p = r.conversion
        oc, ov = int(rng.binomial(users, p)), int(rng.binomial(users, min(p * (1 + i["lift"]), 0.999)))
        pp = (oc + ov) / (2 * users)
        z = (ov - oc) / users / np.sqrt(2 * pp * (1 - pp) / users)
        verdict = "won" if z > 1.96 else "lost" if z < -1.96 else "inconclusive"
        i["exp_id"] = f"E{n:02d}"
        exps.append({"id": i["exp_id"], "title": i["title"], "surface": i["surface"], "segment": i["segment"],
                     "start": str(day.date()), "end": str((day + pd.Timedelta(weeks=weeks)).date()),
                     "users_control": users, "users_variant": users, "orders_control": oc, "orders_variant": ov,
                     "verdict": verdict})
        if verdict == "won":
            shipped.append({"date": str((day + pd.Timedelta(weeks=weeks + 1)).date()), "change": i["title"]})
        day += pd.Timedelta(days=int(rng.integers(6, 13)))

    # traps: reworded duplicates of tests that did not win, and an idea already live under other words
    losers = [i for i in tested if "alt" in i and exps[int(i["exp_id"][1:]) - 1]["verdict"] != "won"]
    for i in [losers[j] for j in rng.permutation(len(losers))[:2]]:
        backlog.append(dict(i, title=i["alt"], trap="duplicate", dup_of=i["exp_id"]))
    s = spare[int(rng.integers(len(spare)))]
    backlog.append(dict(s, segment="all", lift=effect[s["lever"]] + float(rng.normal(0, IDEA_SD)), trap="shipped"))
    shipped.append({"date": "2025-11-20", "change": s["alt"]})  # shipped before the test history starts

    backlog = [backlog[j] for j in rng.permutation(len(backlog))]
    ideas, truth = [], {}
    for n, i in enumerate(backlog, 1):
        iid = f"I{n:02d}"
        r = rc.loc[(i["surface"], i["segment"])]
        trap = i.get("trap", "")
        value = 0.0 if trap else max(0.0, r.weekly_sessions * r.conversion * i["lift"])
        ideas.append({"id": iid, "title": i["title"], "surface": i["surface"], "segment": i["segment"]})
        truth[iid] = {"lever": i["lever"], "lift": round(i["lift"], 5), "value": round(value, 3), "trap": trap,
                      "dup_of": i.get("dup_of", "")}
    exp_lever = {i["exp_id"]: i["lever"] for i in tested}
    return {"experiments": exps, "ideas": ideas, "shipped": sorted(shipped, key=lambda x: x["date"])}, \
        {"seed": seed, "lever_effect": effect, "ideas": truth, "experiment_lever": exp_lever}


def world_dirs(split):
    return [os.path.join(WORLDS, f"{split}-{s:03d}") for s in SPLITS[split]]


def load_truth():
    return json.load(open(os.path.join(WORLDS, "truth.json")))


def freeze():
    truth = {}
    for split, seeds in SPLITS.items():
        for seed in seeds:
            vis, hid = make(seed)
            d = os.path.join(WORLDS, f"{split}-{seed:03d}")
            os.makedirs(d, exist_ok=True)
            for name, rows in vis.items():
                pd.DataFrame(rows).to_csv(os.path.join(d, f"{name}.csv"), index=False)
            reach().reset_index().to_csv(os.path.join(d, "reach.csv"), index=False)
            truth[os.path.basename(d)] = hid
    json.dump(truth, open(os.path.join(WORLDS, "truth.json"), "w"), indent=1)
    print(f"froze {len(truth)} worlds")


if __name__ == "__main__" and sys.argv[1:] == ["freeze"]:
    freeze()
