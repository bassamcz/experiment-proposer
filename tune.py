"""Pick the rules' settings on the tune worlds only. The rule below was written before this ran.

Rule: the highest mean value of the top 5 on tune; ties go to fewer false flags, then to the
80% range covering the truth closest to 80%. Prints the grid to results/tune-grid.txt.
"""
import itertools
import os
import statistics

import evidence
import proposer
import scoring
import worlds

HERE = os.path.dirname(os.path.abspath(__file__))
GRID = {"tau": [0.02, 0.04, 0.06, 0.1], "idea_sd": [0.01, 0.02, 0.04], "match": [0.2, 0.34, 0.5, 1.1],
        "surface": [False, True], "dup": [0.34, 0.5, 0.67], "ship": [0.34, 0.5, 0.67]}


def main():
    truth = worlds.load_truth()
    ws = [(evidence.load(d), truth[os.path.basename(d)]) for d in worlds.world_dirs("tune")]
    rows = []
    for combo in itertools.product(*GRID.values()):
        p = dict(zip(GRID, combo))
        sc = [scoring.score(proposer.briefs(w, proposer.judge_rules(w, p), p=p), t, set(w["experiments"].id)) for w, t in ws]
        cov = sum(s["covered"] for s in sc) / sum(s["intervals"] for s in sc)
        rows.append((statistics.mean(s["value_top5"] for s in sc), -sum(s["false_flags"] for s in sc), -abs(cov - 0.8), p,
                     sum(s["traps_flagged"] for s in sc), cov))
    rows.sort(key=lambda r: r[:3], reverse=True)
    with open(os.path.join(HERE, "results", "tune-grid.txt"), "w") as f:
        f.write("value_top5  false_flags  traps_flagged  coverage  params\n")
        for v, ff, _, p, tf, cov in rows:
            f.write(f"{v:.3f}  {-ff:4}  {tf:3}  {cov:.2f}  {p}\n")
    print("picked", rows[0][3], f"value {rows[0][0]:.3f}")


if __name__ == "__main__":
    main()
