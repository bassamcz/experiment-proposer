"""How well does Advise answer "did we run this before?" on the simulated shops.

  python advise_eval.py freeze          writes worlds/asks.json: 5 questions per shop, drawn with a fixed seed
  python advise_eval.py words           today's word search alone, no AI, no cost
  python advise_eval.py run tune        asks your own Claude Code (free on your plan), one at a time, and keeps every answer
  python advise_eval.py score holdout   scores the kept answers. No AI call

What counts, fixed before Advise was built:
  - repeat   the same change on the same page was tested in this shop, whatever the audience. Right: the true test is named as the same change.
  - near     this change was never tested or shipped here, but another idea that pulls the same lever was. Right: no test or release is called the same change.
  - outside  no idea in any shop is about this. Right: no test or release is called the same change. Naming something close is counted apart.
An answer is {"same": [ids], "close": [ids], "refused": [...]}. Ids are tests (E..), ideas (I..) and releases (R.., the line number in shipped.csv).
`refused` holds what the app turned down because the source does not exist: invented sources are counted there, before the check can hide them.
"""
import json
import os
import random
import re
import sys

import pandas as pd
import yaml

import worlds

HERE = os.path.dirname(os.path.abspath(__file__))
ASKS = os.path.join(HERE, "worlds", "asks.json")


def freeze():
    asks, truth, lev = yaml.safe_load(open(os.path.join(HERE, "asks.yaml"))), worlds.load_truth(), worlds.levers()
    lever = {i["title"]: k for k, ideas in lev.items() for i in ideas}
    alt = {i.get("alt"): i["title"] for ideas in lev.values() for i in ideas}
    assert set(lever) == set(asks["ideas"])
    rng, out, outside = random.Random(20261220), [], []
    for split in worlds.SPLITS:
        for d in worlds.world_dirs(split):
            w = os.path.basename(d)
            e, s = pd.read_csv(os.path.join(d, "experiments.csv")), pd.read_csv(os.path.join(d, "shipped.csv"))
            tested = dict(zip(e.title, e.id))
            gone = set(tested) | {alt.get(c, c) for c in s.change}
            near = [t for t in lever if t not in gone and lever[t] in {lever[x] for x in tested}]
            outside = outside or rng.sample(asks["outside"], len(asks["outside"]))
            rows = ([("repeat", t, tested[t]) for t in rng.sample(list(tested), 2)] + [("near", t, "") for t in rng.sample(near, 2)] + [("outside", "", "")])
            for n, (kind, title, test) in enumerate(rows, 1):
                out.append({"id": f"{w}-{n}", "world": w, "split": split, "kind": kind, "ask": asks["ideas"][title] if title else outside.pop(),
                            "title": title, "test": test, "same_lever": [x for t, x in tested.items() if title and lever[t] == lever[title]]})
    json.dump(out, open(ASKS, "w"), indent=1, ensure_ascii=False)
    print(f"froze {len(out)} questions")


def questions(split):
    return [q for q in json.load(open(ASKS)) if q["split"] == split]


def real_ids(world):
    d = os.path.join(HERE, "worlds", world)
    n = {k: pd.read_csv(os.path.join(d, f"{k}.csv")) for k in ("experiments", "ideas", "shipped")}
    return set(n["experiments"].id) | set(n["ideas"].id) | {f"R{i + 1:02}" for i in range(len(n["shipped"]))}


def score(asked, answers):
    """Only questions with an answer in `answers` count as answered; a missing one counts as wrong."""
    by = {k: [q for q in asked if q["kind"] == k] for k in ("repeat", "near", "outside")}
    got = lambda q: answers.get(q["id"]) or {"same": [], "close": [], "refused": [], "failed": True}
    ran = lambda a: [x for x in a["same"] if x[0] in "ER"]
    ids = {q["world"]: real_ids(q["world"]) for q in asked}
    hit = sum(q["test"] in got(q)["same"] for q in by["repeat"])
    named = sum(q["test"] in got(q)["same"] + got(q)["close"] for q in by["repeat"])
    wrong = {k: sum(bool(ran(got(q))) for q in by[k]) for k in ("near", "outside")}
    extra = sum(bool(set(x for x in got(q)["same"] if x[0] == "E") - {q["test"]}) for q in by["repeat"])
    close = [x in q["same_lever"] for q in by["near"] for x in got(q)["close"] if x[0] == "E"]
    return {"questions": len(asked), "no_answer": sum("failed" in got(q) for q in asked),
            "repeat_found": f"{hit}/{len(by['repeat'])}", "repeat_named_at_all": f"{named}/{len(by['repeat'])}", "repeat_also_calls_another_test_the_same": extra,
            "false_repeat_near": f"{wrong['near']}/{len(by['near'])}", "false_repeat_outside": f"{wrong['outside']}/{len(by['outside'])}",
            "outside_says_nothing_found": f"{sum(not got(q)['same'] + got(q)['close'] and 'failed' not in got(q) for q in by['outside'])}/{len(by['outside'])}",
            "close_tests_on_the_same_lever": f"{sum(close)}/{len(close)}",
            "sources_refused_by_the_app": sum(len(got(q)["refused"]) for q in asked),
            "cited_sources_that_do_not_exist": sum(x not in ids[q["world"]] for q in asked for x in got(q)["same"] + got(q)["close"])}


def listed(split):
    """Added after the holdout ran, so it is not part of score(): when an idea or a release is called the same change, is it?"""
    alt = {i["alt"]: i["title"] for ideas in worlds.levers().values() for i in ideas if i.get("alt")}
    right, said, missed, there = 0, 0, 0, 0
    for q in questions(split):
        d, same = os.path.join(HERE, "worlds", q["world"]), kept().get(split, {}).get(q["id"], {"same": []})["same"]
        ideas, gone = pd.read_csv(os.path.join(d, "ideas.csv")), pd.read_csv(os.path.join(d, "shipped.csv")).change
        title = dict(zip(ideas.id, ideas.title)) | {f"R{n:02}": c for n, c in enumerate(gone, 1)}
        true = {i for i, t in title.items() if q["title"] and alt.get(t, t) == q["title"]}
        mine = {x for x in same if x[0] != "E"}
        right, said, missed, there = right + len(mine & true), said + len(mine), missed + len(true - mine), there + len(true)
    return f"right {right}/{said}, missed {missed} of {there}"


def words(split):
    """The search the app had before Advise, pointed at past tests: shared words, rarest first."""
    import math

    import proposer
    ranks = []
    for q in questions(split):
        if q["kind"] != "repeat":
            continue
        e = pd.read_csv(os.path.join(HERE, "worlds", q["world"], "experiments.csv"))
        bags, ask = [proposer.words(t) for t in e.title], proposer.words(q["ask"])
        idf = {w: math.log(1 + len(bags) / c) for w in ask if (c := sum(w in b for b in bags))}
        pts = [sum(idf.get(w, 0) for w in ask & b) for b in bags]
        mine = pts[list(e.id).index(q["test"])]
        ranks.append(1 + sum(p >= mine for p in pts) - 1 if mine > 0 else 99)
    n = len(ranks)
    print(f"{split}: the true test comes first {sum(r == 1 for r in ranks)}/{n}, in the top 5 {sum(r <= 5 for r in ranks)}/{n}, shares no word {sum(r == 99 for r in ranks)}/{n}")


KEPT = os.path.join(HERE, "results", "advise.json")


def kept():
    return json.load(open(KEPT)) if os.path.exists(KEPT) else {}


def run(split):
    """Ask every question that has no kept answer yet, through the same path as the app. Each shop gets its own data folder."""
    import tempfile

    import agent
    import brain
    brain.LOCAL = os.path.join(HERE, "none.yaml")
    with tempfile.TemporaryDirectory() as tmp:
        for q in questions(split):
            saved = kept()
            mine = saved.setdefault(split, {})
            if q["id"] in mine:
                continue
            brain.HOME = os.path.join(tmp, q["world"])
            os.makedirs(brain.HOME, exist_ok=True)
            brain.write_json(brain.home("settings.json"), {"data_dir": os.path.join(HERE, "worlds", q["world"]), "documents_dir": "", "judge": "rules", "skip_database": True, "ai": "claude-code", "ai_tested": "claude-code"})
            b, card, model, refused, asked, error = brain.Brain(), None, "", [], [], None
            for e in agent.checked(agent.answer(b, [{"role": "user", "text": q["ask"]}], "claude-code", "claude-code", mode="advise"), "advise"):
                if e["type"] == "step":
                    asked.append({"tool": e["tool"], "input": e["input"] if e["tool"] in ("search_past", "run_sql", "search_documents") else None, "ok": e["ok"]})
                    if not e["ok"] and e["tool"] == "advise" and re.search("No such source|Not in any document", str(e["result"])):
                        refused.append(e["result"])
                card = e["card"] if e["type"] == "card" else card
                model = e.get("model", model) if e["type"] == "done" else model
                error = e["text"] if e["type"] == "error" else None
            if card:
                mine[q["id"]] = {k: [r["id"] for r in card[k]] for k in ("same", "close")} | {"verdict": card["verdict"], "sure": card["sure"], "think": card["think"], "refused": refused, "asked": asked, "model": model}
                json.dump(saved, open(KEPT, "w"), indent=1, ensure_ascii=False)
            print(q["id"], q["kind"], q["test"], "->", mine.get(q["id"], {}).get("same"), mine.get(q["id"], {}).get("close"), error or "", flush=True)


if __name__ == "__main__":
    what, split = (sys.argv[1:] + ["", "tune"][len(sys.argv) - 1:])[:2]
    if what == "freeze":
        freeze()
    elif what == "words":
        words(split)
    elif what == "run":
        run(split)
    elif what == "score":
        mine = kept().get(split, {})
        for k, v in score(questions(split), mine).items():
            print(f"{k:42} {v}")
        print(f"{'ideas and releases called the same':42} {listed(split)}")
        print(f"{'answered by':42} {', '.join(sorted({a['model'] for a in mine.values()}))}")
    else:
        print(__doc__)
