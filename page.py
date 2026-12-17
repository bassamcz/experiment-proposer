"""The briefs page, in the Watchdog Board style. One self-contained HTML document.

Evidence (blue, measured) and Estimate (amber, a guess) sit side by side and never share a box.
"""
import html
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

EXTRA_CSS = """
.brief{cursor:default;margin-bottom:16px}.brief:hover{transform:none}
.rk{font-family:var(--disp);font-weight:700;font-size:26px;color:var(--muted);min-width:34px}
.bh{display:flex;gap:14px;align-items:flex-start}.bh .grow{flex:1}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start;margin:14px 0 12px}@media(max-width:820px){.two{grid-template-columns:1fr}}
.side{border-radius:14px;padding:13px 15px;font-size:13px}
.side h4{margin:0 0 8px;font-size:10.5px;letter-spacing:.18em;text-transform:uppercase}
.ev{background:var(--blue-wash);border:1px solid rgba(68,133,182,.2)}.ev h4{color:var(--blue-ink)}
.es{background:var(--amber-wash);border:1px dashed rgba(226,160,23,.55)}.es h4{color:var(--amber-ink)}
.kv{display:flex;gap:22px;flex-wrap:wrap;margin-bottom:8px}.kv b{display:block;font-family:var(--mono);font-size:15px;color:var(--ink)}
.kv span{font-size:11px;color:var(--muted)}
table.t{width:100%;border-collapse:collapse;font-size:12px}table.t td{padding:4px 6px 4px 0;border-top:1px solid var(--line2);vertical-align:top}
table.t td.n{font-family:var(--mono);white-space:nowrap;text-align:right}
.why{color:var(--soft);font-style:italic;margin-top:6px}
.acts{display:flex;gap:8px;flex-wrap:wrap}
button.pill{font:inherit;font-size:12.5px;font-weight:600;border-radius:100px;padding:7px 15px;cursor:pointer;border:1px solid var(--line);background:var(--card);color:var(--ink)}
button.pill.go{background:var(--green);border-color:var(--green);color:#fff}button.pill.no{color:var(--coral-ink)}
button.pill:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.row{display:flex;gap:12px;align-items:center;padding:10px 4px;border-top:1px solid var(--line2);font-size:13.5px}
.row .grow{flex:1}.row .n{font-family:var(--mono);color:var(--soft2)}
pre.hidden{display:none}footer{margin-top:40px;color:var(--muted);font-size:12px}
"""

JS = """
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(r=>r.json());
document.querySelectorAll('[data-decide]').forEach(b=>b.onclick=()=>post('/api/decide',{id:b.dataset.id,status:b.dataset.decide}).then(()=>location.reload()));
const rn=document.getElementById('runnow');if(rn)rn.onclick=()=>{rn.textContent='Ranking...';post('/api/run').then(()=>location.reload())};
document.querySelectorAll('[data-copy]').forEach(b=>b.onclick=async()=>{const t=document.getElementById(b.dataset.copy).textContent;
  try{await navigator.clipboard.writeText(t)}catch(e){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove()}
  b.textContent='Copied';setTimeout(()=>b.textContent='Copy for your AI',1500)});
"""


def esc(x):
    return html.escape(str(x)).replace("\u2014", ",").replace("\u2013", "-")


def pc(x):
    return "n/a" if x is None else f"{x:+.1%}"


def orders(x):
    return "n/a" if x is None else f"{x:+,.1f}"


def head():
    css = open(os.path.join(HERE, "assets", "bricolage.css")).read() + open(os.path.join(HERE, "assets", "board.css")).read()
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Experiment Proposer</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>{css}{EXTRA_CSS}</style></head><body><div class="wrap">'''


def set_aside(b):
    return bool(b["duplicate_of"] or b["shipped"]) or not b["testable"]


def reason(b):
    if b["duplicate_of"]:
        return f"Already tested as {b['duplicate_of']}"
    if b["shipped"]:
        line = b["evidence"]["release_log"]
        return "Already live" + (f": {line[0]}" if line else "")
    return f"Too small to test: {b['estimate']['weeks_to_test_5pct']:.0f} weeks to see a 5% lift"


def ai_prompt(b):
    ev, es = b["evidence"], b["estimate"]
    tests = "\n".join(f"- {t['id']} {t['title']} ({t['surface']}, {t['segment']}): lift {pc(t['lift'])}, "
                      f"95% CI {pc(t['ci_low'])} to {pc(t['ci_high'])}, {t['verdict']}" for t in ev["tests"]) or "- none"
    weeks = math.ceil(es["weeks_to_test_5pct"])
    eo = es["extra_orders_week"]
    est = (f"lift {pc(es['lift'][0])} to {pc(es['lift'][2])} (best guess {pc(es['lift'][1])}), "
           f"{orders(eo[1])} orders per week (range {orders(eo[0])} to {orders(eo[2])})") if eo else "no estimate"
    return f"""Draft an A/B test plan for this idea. Nothing runs until I approve the plan.

Idea {b['id']}: {b['title']}
Where: {b['surface']} page, traffic: {b['segment']}

Evidence (measured):
- {ev['weekly_sessions']:,.0f} sessions a week reach this page, {ev['conversion']:.1%} of them buy
- Related past tests:
{tests}

Estimate (a guess, not a measurement): {est}

Plan: describe the variant, primary metric purchase conversion, 50/50 split, run {weeks} weeks
(enough to see a 5% lift with 80% power), and a stop rule. List what could break the test."""


def side_by_side(b):
    ev, es = b["evidence"], b["estimate"]
    rows = "".join(f'<tr><td class="n">{esc(t["id"])}</td><td>{esc(t["title"])}</td>'
                   f'<td class="n">{pc(t["lift"])}<br><span class="tmeta">{pc(t["ci_low"])} to {pc(t["ci_high"])}</span></td>'
                   f'<td>{esc(t["verdict"])}</td></tr>' for t in ev["tests"][:5])
    more = len(ev["tests"]) - 5
    table = (f'<table class="t">{rows}</table>' + (f'<div class="tmeta">and {more} more</div>' if more > 0 else "")
             if rows else '<div class="tmeta">No related past test. The estimate leans on the prior only.</div>')
    eo = es["extra_orders_week"]
    est = (f'<div class="kv"><div><b>{pc(es["lift"][1])}</b><span>lift, range {pc(es["lift"][0])} to {pc(es["lift"][2])}</span></div>'
           f'<div><b>{orders(eo[1])}</b><span>orders a week, range {orders(eo[0])} to {orders(eo[2])}</span></div>'
           f'<div><b>{es["weeks_to_test_5pct"]:.1f}</b><span>weeks to see a 5% lift</span></div></div>') if eo else '<div class="tmeta">No estimate.</div>'
    n = len(ev["tests"])
    basis = (f'<div class="tmeta">From {n} related past test{"s" if n != 1 else ""}, pulled toward zero because one test is noisy.</div>'
             if n else '<div class="tmeta">No related past test: a wide range around zero.</div>') if eo else ""
    why = basis + (f'<div class="why">{esc(es["why"])}</div>' if es.get("why") else "")
    return (f'<div class="two"><div class="side ev"><h4>Evidence, measured</h4><div class="kv">'
            f'<div><b>{ev["weekly_sessions"]:,.0f}</b><span>sessions a week</span></div>'
            f'<div><b>{ev["conversion"]:.1%}</b><span>buy</span></div></div>{table}</div>'
            f'<div class="side es"><h4>Estimate, a guess</h4>{est}{why}</div></div>')


def chip(d):
    s = (d or {}).get("status", "waiting")
    cls = {"approved": "ok", "rejected": "alert"}.get(s, "watch")
    return f'<span class="stat {cls}"><span class="dt"></span>{esc(s.capitalize())}</span>'


def buttons(b, n):
    return (f'<div class="acts"><button class="pill go" data-decide="approved" data-id="{esc(b["id"])}">Approve</button>'
            f'<button class="pill no" data-decide="rejected" data-id="{esc(b["id"])}">Reject</button>'
            + (f'<button class="pill ghost" data-copy="p{n}">Copy for your AI</button><pre class="hidden" id="p{n}">{esc(ai_prompt(b))}</pre>' if n else "")
            + "</div>")


def render(briefs, decisions, meta):
    ok = [b for b in briefs if not set_aside(b)]
    aside = [b for b in briefs if set_aside(b)]
    status = [(decisions.get(b["id"]) or {}).get("status") for b in briefs]
    counts = [(len(ok), "ranked", "ok"), (status.count("approved"), "approved", "ok"),
              (status.count("rejected"), "rejected", "alert"), (len(aside), "set aside", "watch")]
    top = "".join(f'''<div class="tile brief"><div class="bh"><div class="rk">{n}</div><div class="grow">
<div class="tname">{esc(b["title"])}</div><div class="tmeta">{esc(b["id"])} &middot; {esc(b["surface"])} page &middot; traffic: {esc(b["segment"])}</div></div>
{chip(decisions.get(b["id"]))}</div>{side_by_side(b)}{buttons(b, n)}</div>''' for n, b in enumerate(ok[:5], 1))
    rest = "".join(f'''<div class="row"><span class="n">{n}</span><span class="grow">{esc(b["title"])} <span class="tmeta">{esc(b["surface"])}, {esc(b["segment"])}</span></span>
<span class="n">{orders(b["estimate"]["extra_orders_week"][1] if b["estimate"]["extra_orders_week"] else None)} orders/wk</span>{chip(decisions.get(b["id"]))}{buttons(b, 0)}</div>'''
                   for n, b in enumerate(ok[5:], 6))
    side = "".join(f'<div class="row"><span class="grow">{esc(b["title"])} <span class="tmeta">{esc(b["id"])}</span></span>'
                   f'<span class="tmeta">{esc(reason(b))}</span></div>' for b in aside)
    sec = lambda t, inner: f'<div class="sec"><div class="sec-h"><span class="t">{t}</span><span class="ln"></span></div>{inner}</div>'
    return (head() + f'''<div class="head"><div><span class="eyebrow">Experiment Proposer</span><h1>This week's briefs</h1>
<div class="sub">Ranked from your past tests. Evidence is measured, the estimate is a guess. Nothing runs until you approve it.</div></div>
<div class="asof">source <b>{esc(meta["source"])}</b><br>judge <b>{esc(meta["judge"])}</b><br>ranked <b>{esc(meta["run_at"])}</b><br>
<button class="pill ghost" id="runnow">Run again</button></div></div>
<div class="shell"><div class="summary"><div class="counts">''' + "".join(
        f'<div class="count"><div class="n"><span class="d {c}"></span>{v}</div><div class="l">{esc(lab)}</div></div>' for v, lab, c in counts)
        + "</div></div></div>" + sec("Top 5", top or '<div class="tile">Nothing to rank.</div>')
        + (sec("The rest of the backlog", rest) if rest else "") + (sec("Set aside", side) if side else "")
        + "<footer>Evidence numbers are copied from your CSVs: lift and 95% interval from each test's counts, reach and conversion "
          "from reach.csv. The estimate pools related past tests and pulls them toward zero; how well that works is measured in "
          "METHODOLOGY.md. Display font: Bricolage Grotesque, SIL Open Font License (assets/OFL-Bricolage-Grotesque.txt).</footer>"
        + f"</div><script>{JS}</script></body></html>")
