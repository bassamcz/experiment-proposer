"""docs/results.svg from results/holdout.json: value of the top 5 per proposer, and how often each caught a trap.

The chart shows the holdout only: the worlds nothing was tuned on.
"""
import json
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {"reach only": "Biggest page first", "rules": "Rules (same page, pooled)",
         "deepseek-flash + code math": "DeepSeek V4.1 Flash picks, code estimates",
         "deepseek-flash direct": "DeepSeek V4.1 Flash estimates itself",
         "claude-sonnet-5-5 + code math": "Claude Sonnet 5.5 picks, code estimates",
         "claude-sonnet-5-5 direct": "Claude Sonnet 5.5 estimates itself"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def main():
    res = json.load(open(os.path.join(HERE, "results", "holdout.json")))
    rows = [("Random order", statistics.mean(r["random"] for r in res), None)]
    for k in res[0]["scores"]:
        sc = [r["scores"][k] for r in res]
        rows.append((NAMES.get(k, k), statistics.mean(s["value_top5"] for s in sc),
                     (sum(s["traps_flagged"] for s in sc), sum(s["traps"] for s in sc))))
    rows.sort(key=lambda r: -r[1])
    W, top, bar_x, bar_w, rh = 960, 92, 330, 400, 44
    H = top + rh * len(rows) + 40
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Inter,ui-sans-serif,system-ui,sans-serif">',
           f'<rect width="{W}" height="{H}" rx="18" fill="#F6F8F4"/>',
           '<text x="32" y="40" font-size="19" font-weight="700" fill="#15201A">Holdout: 10 simulated shops nothing was tuned on</text>',
           '<text x="32" y="64" font-size="13" fill="#566055">Bar: true extra orders of the 5 ideas it put first, as a share of the best 5 possible.'
           ' Right: reworded traps it set aside.</text>']
    for n, (name, v, traps) in enumerate(rows):
        y = top + n * rh
        llm = "Sonnet" in name or "DeepSeek" in name
        colour = "#5DB021" if llm else "#4485B6" if name.startswith("Rules") else "#B9C2B5"
        out += [f'<text x="32" y="{y + 21}" font-size="14" fill="#15201A">{esc(name)}</text>',
                f'<rect x="{bar_x}" y="{y + 6}" width="{bar_w}" height="20" rx="6" fill="#E6EAE2"/>',
                f'<rect x="{bar_x}" y="{y + 6}" width="{max(2, bar_w * v):.0f}" height="20" rx="6" fill="{colour}"/>',
                f'<text x="{bar_x + bar_w + 14}" y="{y + 21}" font-size="14" font-weight="700" fill="#15201A">{v:.0%}</text>']
        if traps:
            out.append(f'<text x="{W - 32}" y="{y + 21}" font-size="14" text-anchor="end" fill="#566055">{traps[0]} of {traps[1]} traps</text>')
    out.append("</svg>")
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    open(os.path.join(HERE, "docs", "results.svg"), "w").write("\n".join(out))
    for name, v, traps in rows:
        print(f"{name:42} {v:5.0%}  {'' if not traps else f'{traps[0]}/{traps[1]} traps'}")


if __name__ == "__main__":
    main()
