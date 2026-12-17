"""Turn a folder of past results and a backlog into ranked briefs.

  python proposer.py worlds/holdout-101                 rules, prints the ranked briefs
  python proposer.py worlds/holdout-101 --judge llm     the LLM picks related tests and flags, code does the math
  python proposer.py my-data/ --out briefs.json

A brief has two sides that never mix:
  evidence  measured, copied from the CSVs: reach, conversion, the cited past tests with lift and 95% CI,
            the release-log line it matches
  estimate  a guess: the lift range, extra orders per week, weeks needed to test it
Ranking: testable ideas by estimated extra orders per week, then ideas too small to test, then ideas
flagged as already tested or already live.
"""
import argparse
import json
import re

import evidence
import llm

# Frozen on the tune worlds by tune.py (see METHODOLOGY.md). Not touched after the holdout ran.
PARAMS = {"tau": 0.04, "idea_sd": 0.04, "match": 0.2, "surface": True, "dup": 0.34, "ship": 0.34}
STOP = set("a an and the of to in on for by at as is it its this that be with from before after when your you "
           "their them they than new more show add one each".split())


def words(title):
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP}


def overlap(a, b):
    a, b = words(a), words(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def judge_rules(w, p=PARAMS):
    """Same shape as the LLM's reply: related tests by shared title words (or the same surface), flags by near-identical titles."""
    e, out = w["experiments"], []
    for i in w["ideas"].itertuples():
        related = [r.id for r in e.itertuples() if overlap(i.title, r.title) >= p["match"]
                   or (p["surface"] and r.surface == i.surface)]  # surface: pool every past test on the same page
        dup = [r.id for r in e.itertuples() if r.surface == i.surface and r.segment == i.segment
               and overlap(i.title, r.title) >= p["dup"]]
        live = any(overlap(i.title, c) >= p["ship"] for c in w["shipped"].change)
        out.append({"id": i.id, "related": related, "duplicate_of": dup[0] if dup else "", "shipped": live})
    return out


def judge_llm(w, live=None):
    """The model's judgement per idea, or None when the reply is not cached and live is off (LIVE=1)."""
    reply = llm.judge(evidence.pack_text(w)) if live is None else llm.judge(evidence.pack_text(w), live)
    if reply is None:
        return None
    known = {r.get("id"): r for r in reply if isinstance(r, dict)}
    return [known.get(i, {"id": i, "related": [], "duplicate_of": "", "shipped": False}) for i in w["ideas"].id]


def shrink(rows, p=PARAMS):
    """Lift guess from related tests: a precision-weighted mean pulled toward zero (normal prior, sd tau).
    Each test measures its own idea, so idea-to-idea spread is added to its noise. Returns (low, mid, high), 80%."""
    prec = 1 / p["tau"] ** 2
    total = 0.0
    for r in rows:
        wt = 1 / (r.se ** 2 + p["idea_sd"] ** 2)
        prec += wt
        total += wt * r.lift
    mid, sd = total / prec, (1 / prec + p["idea_sd"] ** 2) ** 0.5
    return mid - evidence.Z80 * sd, mid, mid + evidence.Z80 * sd


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def briefs(w, judged, direct=False, p=PARAMS):
    """Ranked briefs. direct=True takes the judge's own lift range instead of the shrinkage math."""
    e = w["experiments"].set_index("id")
    out = []
    for j, i in zip(judged, w["ideas"].itertuples()):
        cited = [x for x in j.get("related") or [] if isinstance(x, str)]
        rows = [r for r in e.loc[[x for x in cited if x in e.index]].reset_index().itertuples()]
        if direct:
            low, mid, high = (num(j.get(k)) for k in ("lift_low", "lift_mid", "lift_high"))
            if None in (low, mid, high):
                low = mid = high = None
        else:
            low, mid, high = shrink(rows, p)
        weekly, conv = evidence.reach_of(w, i.surface, i.segment)
        ref_weeks = evidence.weeks_to_test(weekly, conv)
        dup, live = str(j.get("duplicate_of") or ""), bool(j.get("shipped"))
        out.append({
            "id": i.id, "title": i.title, "surface": i.surface, "segment": i.segment,
            "cited": cited, "duplicate_of": dup, "shipped": live,
            "lift_low": low, "lift_mid": mid, "lift_high": high,
            "evidence": {
                "weekly_sessions": weekly, "conversion": conv,
                "tests": [{"id": r.id, "title": r.title, "surface": r.surface, "segment": r.segment,
                           "users": int(r.users_control + r.users_variant), "lift": r.lift,
                           "ci_low": r.ci_low, "ci_high": r.ci_high, "verdict": r.verdict} for r in rows],
                "release_log": [c for c in w["shipped"].change if live and overlap(i.title, c) > 0][:1],
            },
            "estimate": {
                "lift": [low, mid, high],
                "extra_orders_week": None if mid is None else [weekly * conv * x for x in (low, mid, high)],
                "weeks_to_test_5pct": ref_weeks,
                "weeks_to_test_mid": evidence.weeks_to_test(weekly, conv, mid) if mid and mid > 0.001 else None,
                "why": str(j.get("why") or "").replace("\u2014", ",").replace("\u2013", "-"),
            },
            "testable": ref_weeks <= evidence.MAX_WEEKS,
        })
    flag = lambda b: bool(b["duplicate_of"] or b["shipped"])
    value = lambda b: b["estimate"]["extra_orders_week"][1] if b["lift_mid"] is not None else 0.0
    out.sort(key=lambda b: (flag(b), not b["testable"], -value(b)))
    for n, b in enumerate(out, 1):
        b["rank"] = n
    return out


def by_reach(w):
    """Reference row: rank by weekly orders on the idea's surface and segment, ignore every past test."""
    rows = briefs(w, [{"id": i} for i in w["ideas"].id])
    return sorted(rows, key=lambda b: -b["evidence"]["weekly_sessions"] * b["evidence"]["conversion"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--judge", choices=["rules", "llm"], default="rules")
    ap.add_argument("--out")
    a = ap.parse_args()
    w = evidence.load(a.folder)
    judged = judge_rules(w) if a.judge == "rules" else judge_llm(w)
    if judged is None:
        raise SystemExit(f"no cached {llm.MODEL} reply for this folder: LIVE=1 calls the API")
    bs = briefs(w, judged)
    if a.out:
        json.dump(bs, open(a.out, "w"), indent=1)
    for b in bs[:10]:
        est = b["estimate"]["extra_orders_week"]
        print(f"{b['rank']:2} {b['id']} {b['title'][:55]:55} {est[1]:+7.1f} orders/wk  cites {','.join(b['cited']) or '-'}"
              f"{'  DUPLICATE' if b['duplicate_of'] else ''}{'  LIVE' if b['shipped'] else ''}{'' if b['testable'] else '  too small'}")


if __name__ == "__main__":
    main()
