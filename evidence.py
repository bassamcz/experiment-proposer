"""The measured side of every brief. Read straight from the input CSVs, no model involved.

A world (or your own data) is one folder: experiments.csv, ideas.csv, shipped.csv, reach.csv.
Every number a brief shows under Evidence comes from here; estimators only add the Estimate side.
"""
import math
import os

import pandas as pd

Z95, Z80, POWER = 1.96, 1.2816, 0.8416  # two-sided 95%, two-sided 80%, 80% power
COLUMNS = {"experiments": ["id", "title", "surface", "segment", "start", "end", "users_control", "users_variant",
                           "orders_control", "orders_variant", "verdict"],
           "ideas": ["id", "title", "surface", "segment"], "shipped": ["date", "change"],
           "reach": ["surface", "segment", "weekly_sessions", "conversion"]}
REF_LIFT, MAX_WEEKS = 0.05, 8  # an idea is "testable" if a 5% lift shows within 8 weeks


def load(folder):
    w = prepare({n: pd.read_csv(os.path.join(folder, f"{n}.csv")) for n in COLUMNS})
    w["name"] = os.path.basename(os.path.normpath(folder))
    return w


def prepare(w):
    """Check the four tables and add lift, standard error and 95% interval to every past test."""
    for n, cols in COLUMNS.items():
        missing = [c for c in cols if c not in w[n].columns]
        if missing:
            raise ValueError(f"{n}.csv is missing {', '.join(missing)}. Found: {', '.join(w[n].columns)}.")
    have = set(zip(w["reach"].surface, w["reach"].segment))
    gaps = sorted({(r.surface, r.segment) for n in ("experiments", "ideas") for r in w[n].itertuples()} - have)
    if gaps:
        raise ValueError(f"reach.csv has no row for: {', '.join(f'{a} / {b}' for a, b in gaps)}.")
    e = w["experiments"]
    pc, pv = e.orders_control / e.users_control, e.orders_variant / e.users_variant
    e["lift"] = pv / pc - 1  # relative change in purchase conversion
    e["se"] = ((pv * (1 - pv) / e.users_variant) / pc**2 + (pv**2 * pc * (1 - pc) / e.users_control) / pc**4) ** 0.5
    e["ci_low"], e["ci_high"] = e.lift - Z95 * e.se, e.lift + Z95 * e.se
    return w


def reach_of(w, surface, segment):
    r = w["reach"].set_index(["surface", "segment"]).loc[(surface, segment)]
    return float(r.weekly_sessions), float(r.conversion)


def weeks_to_test(weekly, p, lift=REF_LIFT):
    """Weeks for a 50/50 test to detect `lift` (relative) with 80% power at 5% two-sided."""
    p2 = min(p * (1 + lift), 0.999)
    n = (Z95 + POWER) ** 2 * (p * (1 - p) + p2 * (1 - p2)) / (p2 - p) ** 2
    return 2 * n / weekly


def experiment_line(r):
    return (f"{r.id} | {r.title} | {r.surface} | {r.segment} | {r.start} to {r.end} | "
            f"{r.users_control + r.users_variant} users | lift {r.lift:+.1%} (95% CI {r.ci_low:+.1%} to {r.ci_high:+.1%}) | {r.verdict}")


def pack_text(w):
    """The whole evidence pack as text: what an LLM sees, and what the rules see as tables."""
    e, i, s = w["experiments"], w["ideas"], w["shipped"]
    reach = "\n".join(f"{r.surface} | {r.segment} | {r.weekly_sessions:,.0f} sessions/week | conversion {r.conversion:.1%}"
                      for r in w["reach"].itertuples())
    return (f"PAST EXPERIMENTS (lift = relative change in purchase conversion, variant vs control)\n"
            + "\n".join(experiment_line(r) for r in e.itertuples())
            + "\n\nRELEASE LOG (changes already live)\n" + "\n".join(f"{r.date} | {r.change}" for r in s.itertuples())
            + "\n\nREACH (sessions reaching each surface, by traffic source)\n" + reach
            + "\n\nBACKLOG (untested ideas to rank)\n"
            + "\n".join(f"{r.id} | {r.title} | {r.surface} | {r.segment}" for r in i.itertuples()))


def is_finite(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x))
