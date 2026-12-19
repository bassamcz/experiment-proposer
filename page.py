"""The web pages, in the Watchdog Board style: experiments on the left, the chat always on the right.

Measured numbers are blue, guesses are amber and dashed, and the two never share a box.
"""
import html
import json
import math
import os
import re
import sys

import agent
import brain
import evidence
import llm
import sources

HERE = os.path.dirname(os.path.abspath(__file__))
SHOWN = HERE.replace(os.path.expanduser("~"), "~", 1)  # shorter, and no user name on a screenshot
GROUPS = [("unknown", "Nothing to go on yet", "No past test is like these, so there is no real guess. Testing one would teach you something new."),
          ("not_now", "Not now", "Similar tests lost here, so the best guess is a loss."),
          ("too_small", "Too few visitors", "The test would need more than 8 weeks to show a 5% change."),
          ("done", "Already done", "Tested before, or already live.")]


def esc(x):
    return html.escape(str(x)).replace("\u2014", ",").replace("\u2013", "-")


def pc(x, d=1):
    return "n/a" if x is None else f"{x:+.{d}%}"


def num(x, sign=False):
    d = 0 if x == 0 or abs(x) >= 10 else 1 if abs(x) >= 1 and round(x, 1) != round(x) else 0 if abs(x) >= 1 else min(6, 2 - math.floor(math.log10(abs(x))))
    return f"{x:{'+' if sign else ''},.{d}f}"


def weeks(b):
    return math.ceil(b["estimate"]["weeks_to_test_5pct"])


def who(b):
    return f"{b['surface']} page, " + ("all visitors" if b["segment"] == "all" else f"visitors from {b['segment']}")


def verdict(t):
    return {"won": "won", "lost": "lost"}.get(t["verdict"], "too close to call")


def rests_on(b):
    tests = b["evidence"]["tests"]
    if not tests:
        return "No past test is like it, so the guess is wide."
    return "Based on " + " and ".join([f"{t['id']} ({pc(t['lift'])}, {verdict(t)}{'' if t['surface'] == b['surface'] else ', on the ' + t['surface'] + ' page'})" for t in tests[:3]]) + (f" and {len(tests) - 3} more." if len(tests) > 3 else ".")


def twins(br, b):
    """Other suggestions with the same expected lift, because they rest on the same tests."""
    return [x["id"] for x in br.briefs if x["id"] != b["id"] and x["group"] == b["group"] == "suggested" and b["cited"] and set(x["cited"]) == set(b["cited"])]


def twin_note(br, b):
    t = twins(br, b)
    return f" {' and '.join(t)} rest{'s' * (len(t) == 1)} on the same past tests, so the expected lift is the same. Those tests cannot tell them apart." if t else ""


def clear_chance(b):
    """Chance that the planned test ends in a clear win if the best guess is exactly right (normal approximation)."""
    es = b["estimate"]
    z = (evidence.Z95 + evidence.POWER) * es["lift"][1] / evidence.REF_LIFT * math.sqrt(weeks(b) / es["weeks_to_test_5pct"])
    return 0.5 * (1 + math.erf((z - evidence.Z95) / math.sqrt(2)))


def reason(b):
    if b["duplicate_of"]:
        return f"Already tested as {b['duplicate_of']}."
    if b["shipped"]:
        line = b["evidence"]["release_log"]
        return "Already live" + (f": {line[0]}." if line else ".")
    return b["estimate"]["why"] or rests_on(b)


def ai_prompt(b, goal=None):
    """The test brief, ready to paste into any AI."""
    ev, es = b["evidence"], b["estimate"]
    tests = "\n".join(f"- {t['id']} {t['title']} ({t['surface']}, {t['segment']}): lift {pc(t['lift'])}, "
                      f"95% CI {pc(t['ci_low'])} to {pc(t['ci_high'])}, {t['verdict']}" for t in ev["tests"]) or "- none"
    eo = es["extra_orders_week"]
    est = (f"lift {pc(es['lift'][0])} to {pc(es['lift'][2])} (best guess {pc(es['lift'][1])}), "
           f"{num(eo[1], True)} orders per week (range {num(eo[0], True)} to {num(eo[2], True)})") if eo else "no estimate"
    aim = f"\nGoal: {num(goal['target'])} {goal['metric']} by {goal['by']}, now {num(goal['now'])}\n" if goal else ""
    return f"""Draft an A/B test plan for this idea. Nothing runs until I approve the plan.

Idea {b['id']}: {b['title']}
Where: {who(b)}
{aim}
Evidence (measured):
- {ev['weekly_sessions']:,.0f} sessions a week reach this page, {ev['conversion']:.1%} of them buy
- Related past tests:
{tests}

Estimate (a guess, not a measurement): {est}

Plan: describe the variant, primary metric purchase conversion, 50/50 split, run {weeks(b)} weeks
(enough to see a 5% lift with 80% power), and a stop rule. List what could break the test."""


# ---------- shell and chat ----------

def shell(b, title, here, body, about=None, busy=False):
    st = agent.status(b.cfg)
    here_chat = st["ok"] and st["ai"] != "own-agent"
    chat = {"starters": [f"What could go wrong with {about}?", f"Is there a better idea than {about}?", "Show me the past tests like this one"]
            if about else ["What should we test next, and how far does it get us to the goal?", "What did we learn from the tests that lost?"] if b.ready else ["What can you see so far?"],
            "jobs": b.ready and not about, "about": about, "off": "" if here_chat else agent.NO_CHAT if st["ok"] else "You can ask about your tests, ideas and numbers here once an AI is connected."}
    nav = "".join(f'<a href="{u}"{" aria-current=page" if u == here else ""}>{t}</a>' for u, t in ((("/", "Experiments"), ("/connections", "Connections")) if b.ready else (("/connections", "Set up"),)))
    wait = '<div class="strip wait" id="busy" role="status"><span class="spin"></span>Your AI is reading your ideas and documents.</div>' if busy and b.ready else ""
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} | Experiment Proposer</title><link rel="icon" href="data:,">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css"></head><body>
<header class="top"><a class="brand" href="/">Experiment <b>Proposer</b></a><nav aria-label="Pages">{nav}</nav></header>{wait}
<div class="cols"><main>{body}</main>
<aside id="chat" class="chat" aria-label="Ask about your experiments" data-chat="{esc(json.dumps(chat))}" data-ids="{esc(json.dumps([x["id"] for x in b.briefs]))}" data-tests="{esc(json.dumps(list(b.w["experiments"].id)))}">
<div class="ch"><div><h2>Ask about your experiments</h2><p id="aistate">{ai_state(b.cfg)}</p></div>
<button class="link" id="newchat" hidden>New chat</button><button class="link only-small" id="closechat">Close</button></div>
<div class="log" id="log" role="log" aria-live="polite"></div>
<form id="ask"><div class="modes" role="group" aria-label="What you want">{"".join(f'<button type="button" data-mode="{m}" aria-pressed="false"{"" if here_chat and b.ready else " disabled"}>{t}</button>' for m, t in (("advise", "Advise"), ("propose", "Propose")))}<small id="modehint"></small></div><label class="sr" for="q">Your question</label><textarea id="q" rows="2" placeholder="{esc(f'Ask about {about}' if about else 'Ask for an idea, a number or a past test')}"{"" if here_chat else " disabled"}></textarea>
<button class="go" id="send"{"" if here_chat else " disabled"}>Send</button></form></aside></div>
<button class="go openchat only-small" id="openchat"{"" if here_chat else " hidden"}>Ask the AI</button>
<script src="/app.js"></script></body></html>'''


# ---------- home ----------

def goal_card(b):
    g = b.goal()
    form = goal_form(b, g)
    if not g:
        return f'''<section class="card goal"><h2>What is the one number you want to grow?</h2>
<p class="soft">Every suggestion is then shown as a step towards it.</p><button class="go" data-open="goalform">Set your goal</button></section>{form}'''
    full = max(g["target"], g["now"], 1e-9)
    top = next((x for x in b.briefs if x["group"] == "suggested"), None)
    sh = b.share(top) if top else None
    step = max(0, min(sh["mid"], full - g["now"])) if sh else 0
    note = f'<p class="note">{esc(g["note"])}</p>' if g.get("note") else ""
    reached = g["gap"] <= 0
    legend = (f'<span class="lg g"></span>Now <span class="lg a"></span>{esc(top["id"])} alone, best guess {num(sh["mid"], True)}' if step else "Now")
    return f'''<section class="card goal"><div class="gh"><div><h2>Goal: {num(g["target"])} {esc(g["metric"])}<span> by {esc(nice_date(g["by"]))}</span></h2></div>
<button class="link" data-open="goalform">Edit goal</button></div>
<div class="bar" role="img" aria-label="{num(g["now"])} now, goal {num(g["target"])}"><i class="now" style="width:{g["now"] / full:.2%}"></i><i class="next" style="width:{step / full:.2%}"></i></div>
<div class="gl"><span><b>{num(g["now"])}</b> now</span><span>{"Goal reached. Set the next one." if reached else f"<b>{num(g['gap'])}</b> to go"}</span></div>
<div class="legend">{legend}</div>{note}</section>{form}'''


def nice_date(s):
    try:
        return brain.dt.date.fromisoformat(s).strftime("%-d %B %Y")
    except ValueError:
        return s


def goal_form(b, g):
    g = g or {"metric": "orders a week", "now": b.orders_now() or "", "target": "", "by": "", "per_order": 1, "note": ""}
    f = lambda n, label, typ, hint="", extra="": f'<label>{label}<input name="{n}" type="{typ}" value="{esc(g.get(n, ""))}" {extra}>{f"<small>{hint}</small>" if hint else ""}</label>'
    return f'''<dialog id="goalform"><form method="dialog" data-goal><h2>Your goal</h2>
{f("metric", "What do you want to grow?", "text", "A weekly number, like orders a week", "required maxlength=60")}
<div class="pair">{f("now", "Today", "number", "", "required step=any min=0")}{f("target", "Goal", "number", "", "required step=any min=0")}</div>
{f("by", "By when", "date", "", "required")}
{f("per_order", "What one extra order adds to it", "number", "1 if you count orders. If you count money, the value of one order.", "required step=any min=0")}
<label>What else should the AI know? <small>Optional. Rules, limits, how you want to get there.</small><textarea name="note" rows="3" maxlength="600">{esc(g.get("note", ""))}</textarea></label>
<p class="err" role="alert"></p><div class="acts"><button class="go" value="save">Save goal</button><button class="plain" value="cancel" formnovalidate>Cancel</button></div></form></dialog>'''


def chip(d):
    s = (d or {}).get("status")
    return f'<span class="stat {"ok" if s == "approved" else "off"}">{"Approved" if s == "approved" else "Rejected"}</span>' if s else ""


def decide(b, d):
    s, i = (d or {}).get("status"), esc(b["id"])
    if s:
        return f'<button class="plain" data-decide="waiting" data-id="{i}">Undo {"approval" if s == "approved" else "rejection"}</button>'
    return f'<button class="plain" data-decide="approved" data-id="{i}">Approve</button><button class="plain" data-decide="rejected" data-id="{i}">Reject</button>'


def facts(br, b):
    """The guess in three numbers."""
    eo, sh, g = b["estimate"]["extra_orders_week"], br.share(b), br.goal()
    out = [(num(eo[1], True), "orders a week, best guess", f"{num(eo[0], True)} to {num(eo[2], True)} in 8 of 10 cases")] if eo else []
    if sh:
        out.append((f"{max(0, sh['gap_share']):.0%}", "of the way to the goal", f"{num(sh['mid'], True)} of the {num(g['gap'])} to go"))
    out.append((f"{weeks(b)} week{'s' * (weeks(b) != 1)}", "to test", "to see a change of 5% or more"))
    return '<dl class="facts">' + "".join(f"<div><dt>{l}</dt><dd>{v}</dd><small>{s}</small></div>" for v, l, s in out) + "</dl>"


def doc_note(br, b):
    r = br.review.get(b["id"])
    if not r:
        return ""
    return f'<div class="doc {r["fit"]}"><b>{"Your documents speak against it" if r["fit"] == "against" else "Your documents support it"}</b> {esc(r["note"])} <small>From {esc(r["title"])}</small></div>'


def row(br, b, d, opened=False):
    eo = b["estimate"]["extra_orders_week"]
    warn = '<span class="stat watch">Check first</span>' if (br.review.get(b["id"]) or {}).get("fit") == "against" else ""
    inner = f'<p class="why">{esc(reason(b))} <span class="soft">{esc((rests_on(b) if b["estimate"]["why"] else "") + twin_note(br, b)) if not (b["duplicate_of"] or b["shipped"]) else ""}</span></p>'
    return f'''<details class="row" id="{esc(b["id"])}"{" open" if opened else ""}><summary><span class="rk">{b["rank"]}</span>
<span class="rt"><span class="tname">{esc(b["title"])}</span><span class="tmeta">{esc(b["id"])} · {esc(who(b))}</span></span>
<span class="chips">{warn}{chip(d)}</span><span class="rn">{f"{num(eo[1], True)}<small>orders a week</small>" if eo and b["group"] != "done" else ""}</span><span class="cv" aria-hidden="true"></span></summary>
<div class="in">{inner}{facts(br, b) if b["group"] != "done" else ""}{doc_note(br, b)}
<div class="acts"><a class="go" href="/experiment/{esc(b["id"])}">More details</a>{decide(b, d) if b["group"] != "done" else ""}</div></div></details>'''


def home(br, busy=False):
    d = br.decisions()
    ok = [b for b in br.briefs if b["group"] == "suggested"]
    first = next((b["id"] for b in ok if b["id"] not in d), None)
    lst = "".join(row(br, b, d.get(b["id"]), b["id"] == first) for b in ok)
    waiting = busy and br.judge == "rules" and br.cfg["judge"] == "llm" and not br.w["ideas"].empty  # never show an order the AI has not seen
    if waiting:
        lst = f'<div class="card empty" id="ranking"><h3>Your AI is ranking {len(br.w["ideas"])} ideas</h3><p>It looks for the past tests behind each one. This takes about a minute, and the list opens by itself.</p></div>'
    elif not br.briefs:
        lst = f'''<div class="card empty"><h3>No ideas to rank yet</h3><p>Read so far: {found(br)}. Ask the AI for a first idea, or add your own list. An idea is ranked when its page has past tests or known traffic.</p>
<button class="go" data-ask="We need a new experiment. What can we do?">Ask the AI for an idea</button> <a class="plain" href="/connections#tests">Add ideas</a></div>'''
    elif not ok:
        lst = '<div class="card empty"><h3>Nothing looks like a win right now</h3><p>Your past tests speak against every idea below. Ask the AI for a new one.</p></div>'
    rest = "".join(f'<details class="grp"><summary>{t} <span>{len(rows)}</span><small>{s}</small><i class="cv" aria-hidden="true"></i></summary>{"".join(row(br, b, d.get(b["id"])) for b in rows)}</details>'
                   for g, t, s in GROUPS if not waiting and (rows := [b for b in br.briefs if b["group"] == g]))
    if br.unplaced:
        rest += (f'<details class="grp"><summary>Cannot rank yet <span>{len(br.unplaced)}</span><small>These have no page, or their page has no past tests or traffic numbers. A label like page:cart on the ticket sets the page.</small><i class="cv" aria-hidden="true"></i></summary><ul class="plainlist">'
                 + "".join(f"<li>{esc(u['id'])} {esc(u['title'])}</li>" for u in br.unplaced[:100]) + "</ul></details>")
    by = "simple rules" if br.judge == "rules" else "your past tests"
    body = f'''<h1>What to test next</h1>{problems(br)}{goal_card(br)}
<div class="lh"><h2>Suggested experiments</h2>{"" if waiting else f'<span class="soft">Ranked by {by}. The numbers are guesses.</span><button class="link" data-run>Rank again</button>'}</div>
<div class="list">{lst}</div>{rest}'''
    return shell(br, "What to test next", "/", body, busy=busy)


def problems(br):
    return "".join(f'<div class="problem" role="alert">{esc(e)} <a href="/connections">Open Connections</a></div>' for e in br.errors)


# ---------- one experiment ----------

def forest(b):
    """Every related past test as a dot with its 95% range, and the guess under them."""
    tests, es = b["evidence"]["tests"][:8], b["estimate"]
    rows = [(t["id"], f"{t['title']} ({t['surface']} page)", t["lift"], t["ci_low"], t["ci_high"], False) for t in tests] + ([(b["id"], "The guess for this idea", es["lift"][1], es["lift"][0], es["lift"][2], True)] if es["lift"] else [])
    lo, hi = min(min(r[3] for r in rows), -.02), max(max(r[4] for r in rows), .02)
    pad = (hi - lo) * .06
    lo, hi, w, top, rh = lo - pad, hi + pad, 640, 26, 46
    x = lambda v: round(8 + (v - lo) / (hi - lo) * (w - 16), 1)
    step = next(s for s in (.02, .05, .1, .2, .5, 1, 5) if (hi - lo) / s <= 7)
    ticks = [k * step for k in range(math.ceil(lo / step), math.floor(hi / step) + 1)]
    h = top + rh * len(rows) + 4
    out = [f'<line x1="{x(t)}" y1="{top - 6}" x2="{x(t)}" y2="{h}" class="{"z" if abs(t) < 1e-9 else "tk"}"/><text x="{x(t)}" y="12" class="tx" text-anchor="{"start" if x(t) < 20 else "end" if x(t) > w - 20 else "middle"}">{"no change" if abs(t) < 1e-9 else pc(t, 0)}</text>' for t in ticks]
    for n, (i, title, m, a, z, guess) in enumerate(rows):
        y = top + rh * n + 32
        out.append(f'<text x="8" y="{y - 14}" class="lb">{esc(i)} {esc(title if len(title) < 62 else title[:60] + "...")}</text><line x1="{x(a)}" y1="{y}" x2="{x(z)}" y2="{y}" class="{"gs" if guess else "ci"}"/><circle cx="{x(m)}" cy="{y}" r="5.5" class="{"gd" if guess else "cd"}"/>')
    label = "; ".join(f"{i} {pc(m)} ({pc(a)} to {pc(z)})" for i, _, m, a, z, _ in rows)
    return f'<svg class="forest" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">{"".join(out)}</svg>'


def past(br, t):
    """One past test: what was measured, and which suggestions rest on it."""
    uses = "".join(f'<li><a href="/experiment/{esc(x["id"])}">{esc(x["id"])} {esc(x["title"])}</a></li>' for x in br.briefs if t.id in x["cited"])
    row = lambda name, n, k: f'<tr><td>{name}</td><td class="n">{int(n):,}</td><td class="n">{int(k):,}</td><td class="n">{k / n:.1%}</td></tr>'
    words = {"won": "The new version won.", "lost": "The new version lost."}.get(t.verdict, "Too close to call. That does not prove the change does nothing.")
    return shell(br, t.title, "/", f'''<a class="back" href="/">All experiments</a><h1>{esc(t.title)}</h1><p class="sub">{esc(t.id)} · past test · {esc(t.surface)} page, {"all visitors" if t.segment == "all" else esc(t.segment)} · {esc(nice_date(str(t.start)[:10]))} to {esc(nice_date(str(t.end)[:10]))}</p>
<section class="card"><h2>{words}</h2><p>{pc(t.lift)} orders per visitor, 95% range {pc(t.ci_low)} to {pc(t.ci_high)}. This was measured.</p>
<div class="scroll"><table><thead><tr><th>Version</th><th class="n">Visitors</th><th class="n">Orders</th><th class="n">Buy</th></tr></thead><tbody>{row("Old", t.users_control, t.orders_control)}{row("New", t.users_variant, t.orders_variant)}</tbody></table></div></section>
{f'<section class="card"><h2>Ideas that rest on it</h2><ul class="plan">{uses}</ul></section>' if uses else ""}''')


def detail(br, b):
    d, g, sh = br.decisions().get(b["id"]), br.goal(), br.share(b)
    ev, es, i = b["evidence"], b["estimate"], esc(b["id"])
    eo, tests = es["extra_orders_week"], ev["tests"]
    status = {"done": f'<div class="problem">{esc(reason(b))}</div>', "too_small": '<div class="problem">Too few visitors: this test would need more than 8 weeks to show a 5% change.</div>',
              "unknown": '<div class="problem">No past test is like this one, so there is no real guess. The range is wide in both directions.</div>',
              "not_now": '<div class="problem">Not suggested now: similar tests lost here, so the best guess is a loss.</div>'}.get(b["group"], "")
    table = "".join(f'<tr><td><a href="/test/{esc(t["id"])}">{esc(t["id"])}</a></td><td>{esc(t["title"])}<small>{esc(t["surface"])} page, {"all visitors" if t["segment"] == "all" else esc(t["segment"])}</small></td>'
                    f'<td class="n">{pc(t["lift"])}<small>{pc(t["ci_low"])} to {pc(t["ci_high"])}</small></td><td>{verdict(t).capitalize()}</td></tr>' for t in tests)
    past = (f'{forest(b)}<p class="cap">Blue is measured: the dot is the result, the line its 95% range. Amber is the guess for this idea, with its 80% range.</p>'
            f'<details class="more"><summary>See the numbers</summary><div class="scroll"><table><thead><tr><th>Test</th><th>Change</th><th class="n">Lift</th><th>Result</th></tr></thead><tbody>{table}</tbody></table></div></details>'
            if tests else "<p>No past test is like this one. The guess starts at no change, with a wide range.</p>")
    if sh:
        left = f"{max(0, sh['gap_share']):.0%} of the {num(g['gap'])} still missing" if sh["mid"] > 0 else "no step forward at the best guess"
        goal = f'''<div class="steps"><div><small>Now</small><b>{num(g["now"])}</b></div><div class="gz"><small>With this change, best guess</small><b>{num(g["now"] + sh["mid"])}</b><small>between {num(g["now"] + sh["low"])} and {num(g["now"] + sh["high"])}</small></div>
<div><small>Goal, {esc(nice_date(g["by"]))}</small><b>{num(g["target"])}</b></div></div><p>That is {left}, in {esc(g["metric"])}.
{"The low end is below today: it could also cost orders. That is why you test before you ship." if sh["low"] < 0 else ""} Do not add up the guesses of several ideas. Ideas that work the same way overlap.</p>'''
    elif eo:
        goal = f'''<p>{num(eo[1], True)} orders a week at the best guess, between {num(eo[0], True)} and {num(eo[2], True)}.</p>''' + ("" if g else '<a class="plain" href="/">Set a goal to see how far this gets you</a>')
    else:
        goal = "<p>No guess for this one.</p>"
    r = br.review.get(b["id"])
    docs = (f'<div class="doc {r["fit"]}"><b>{"Speaks against it" if r["fit"] == "against" else "Supports it"}</b> {esc(r["note"])}<blockquote>{esc(r["quote"])}</blockquote><small>{esc(r["title"])}</small></div>' if r else
            '<p class="soft">The AI found nothing in your documents for or against this idea.</p>' if br.docs and br.judge != "rules" else '<p class="soft">Not checked against documents yet. <a href="/connections">Add decks, pages or notes</a></p>')
    against, said = bool(r and r["fit"] == "against"), f'<section class="card"><h2>What your documents say</h2>{docs}</section>'
    visitors = round(ev["weekly_sessions"] * weeks(b))
    small = (f'<p>The best guess is a change of {pc(es["lift"][1])}. If that is exactly right, this test has about a {clear_chance(b):.0%} chance to show a clear win. '
             f'"Too close to call" would not mean the idea is bad.</p>' if b["group"] == "suggested" else "")
    watch = "<li>Watch what the warning above is about too. The order count alone will not show that harm.</li>" if against else ""
    plan = f'''<ol class="plan"><li>Show the change to half of the visitors, the old page to the other half.</li><li>Count how many buy. Now {ev["conversion"]:.1%} of visits to this page end in an order.</li>
<li>Run it for {weeks(b)} week{"s" * (weeks(b) != 1)}, about {visitors:,} visits. That is enough to see a 5% change.</li>{watch}<li>Do not stop early because it looks good or bad.</li></ol>{small}'''
    body = f'''<a class="back" href="/#{i}">All experiments</a><h1>{esc(b["title"])}</h1><p class="sub">{i} · {esc(who(b))} {chip(d)}</p>{status}
<div class="acts top-acts">{(decide(b, d) if against else decide_big(b, d)) if b["group"] != "done" else ""}<button class="plain" data-copy="brief">Copy for your AI</button><pre id="brief" hidden>{esc(ai_prompt(b, g))}</pre>{'<p class="soft">Approve only notes your decision here. It starts nothing and tells nobody.</p>' if b["group"] != "done" and not d else ""}</div>
{said if against else ""}<section class="card"><h2>Why this one</h2><p>{esc((es["why"] or rests_on(b)) + twin_note(br, b))}</p>{past}</section>
<section class="card"><h2>What it could do for the goal</h2>{goal}</section>
{"" if against else said}
{f'<section class="card"><h2>How to test it</h2>{plan}</section>' if b["group"] != "done" else ""}
<p class="foot">{ev["weekly_sessions"]:,.0f} visits reach this page in an average week. The guess averages the related tests and pulls them towards zero, because one test alone is often lucky.</p>'''
    return shell(br, b["title"], "", body, about=b["id"])


def decide_big(b, d):
    s = decide(b, d)
    return s if d else s.replace('class="plain"', 'class="go"', 1)


# ---------- connections ----------

FORMS = {
    "growthbook": ("GrowthBook", "Past tests and their results", [("url", "Address", "https://api.growthbook.io", "Change it only if you host GrowthBook yourself"), ("metric", "Main metric", "", "Optional: name or id. Empty uses each test's first goal")],
                   "Tag tests with page:cart (and audience:email) so the app knows where they ran."),
    "asana": ("Asana", "Ideas waiting in your backlog", [("project", "Project link", "", "Open the project in Asana and copy the address from your browser")],
              "Open tasks are read. Tag them with page:cart so they can be ranked. The token is a personal access token from Asana's developer console."),
    "jira": ("Jira", "Ideas waiting in your backlog", [("url", "Address", "", "https://your-team.atlassian.net"), ("email", "Your Atlassian email", "", ""), ("jql", "Which tickets", "", "JQL, for example: labels = experiment-idea AND statusCategory != Done")],
             "Label tickets with page:cart so they can be ranked."),
    "confluence": ("Confluence", "Strategy, research and rules", [("url", "Address", "", "https://your-team.atlassian.net"), ("email", "Your Atlassian email", "", ""), ("space", "Space key", "", "The short code in the space's address, for example GROWTH")], "Every page of that space becomes searchable."),
}


def tests_step(br):
    """Files and GrowthBook: where past tests come from. Ideas and documents can come along."""
    files = sorted(os.listdir(brain.home("files"))) if os.path.isdir(brain.home("files")) else []
    flist = "".join(f'<li>{esc(f)} <button class="link" data-remove="{esc(f)}" aria-label="Remove {esc(f)}">Remove</button></li>' for f in files)
    need, miss = evidence.COLUMNS["experiments"], ""
    if not len(br.w["experiments"]):
        near = [(sum(c not in df.columns for c in need), n, df) for n, dfs in br.extra.items() for df in dfs]
        if near and (best := min(near, key=lambda x: x[0]))[0] < len(need):
            miss = f"{best[1]}.csv is not a list of past tests yet. Missing columns: {', '.join(c for c in need if c not in best[2].columns)}."
        elif files:
            miss = "No past tests found in these files yet. They belong in a CSV with the columns below."
    return f'''<p>One row per finished test. Your ideas, strategy and research can go in too, and make the answers better.</p><ul class="plainlist">{flist}</ul>{f'<div class="problem">{esc(miss)}</div>' if miss else ""}
<div class="src plainsrc"><label class="{"plain" if len(br.w["experiments"]) else "go"} file">Add files<input type="file" multiple accept=".pptx,.docx,.pdf,.md,.txt,.csv" data-upload></label><p class="err" role="alert"></p></div>
<details class="more"><summary>Which columns the CSVs need</summary><p class="soft"><b>Past tests:</b> {", ".join(need)}</p><p class="soft"><b>Ideas:</b> {", ".join(evidence.COLUMNS["ideas"])}</p><p class="soft">Surface is the page, such as cart. Segment is all, or an audience such as email. Your AI agent can make these from any export.</p></details>
{connector(br, "growthbook")}'''


def database_step(br):
    db = br.cfg["sources"].get("database", {}).get("target", "")
    db = "" if brain.has_password(db) else db  # refused anyway; never show it
    skip = "" if br.db_ok or br.cfg.get("skip_database") else '<button type="button" class="link" data-skip>Go on without a database</button>'
    off = '<button type="button" class="plain" data-disconnect="database">Disconnect</button>' if br.cfg["sources"].get("database") else ""
    return f'''<p>Your AI writes SQL on it to answer questions about your numbers. It can only read.</p><form data-source="database"><label>Address<input name="target" value="{esc(db)}" placeholder="postgresql://reader@host/shop, or a path to a DuckDB or SQLite file, or a folder of CSV files" required autocomplete="off" spellcheck="false"></label>
<p class="soft">Use a login that can only read. For Postgres, set the password as PGPASSWORD before you start the app.</p><p class="err" role="alert"></p><div class="acts"><button class="{"plain" if br.db_ok else "go"}">{"Read again" if br.db_ok else "Connect"}</button>{off}{skip}</div></form>'''


def agent_line(id):
    """The one line that has the person's own AI agent do the whole setup, or what is left of it."""
    return f'''<div class="code"><code id="{id}">Set up Experiment Proposer for me: follow {esc(SHOWN)}/INSTALL-WITH-AI.md</code><button type="button" class="plain" data-copy="{id}">Copy</button></div>'''


def ai_step(br):
    """Pick who answers: a tool that is already signed in here, or a provider and its key. People never pick a model."""
    st, keys = agent.status(br.cfg), {k: agent.key_for(k) for k in agent.APIS}
    claude, cur = agent.available()["claude-code"], st["ai"] if st["ok"] else None
    off = lambda k, text: f'<button type="button" class="plain" data-ai-off="{k}">{text}</button>'
    bad = f'<div class="problem">{esc(agent.AIS[st["ai"]])} did not answer the last time: {esc(st["error"])}</div>' if st["error"] else ""
    now = ""
    if cur:
        again = "" if cur == "own-agent" else f'<button class="{"go" if st["error"] else "plain"}">Test again</button>'
        used = f" Used so far: ${sum(agent.spent(br, cur)):.2f}." if cur in agent.APIS else ""
        what = "Your AI agent ranks your ideas. Ask it in its own chat." if cur == "own-agent" else f"{agent.AIS[cur]} ranks your ideas and answers in the chat.{used}"
        now = f'''<form data-ai><input type="hidden" name="ai" value="{cur}"><p>{what}</p><p class="err" role="alert"></p><div class="acts">{again}{off(cur, f"Remove the {llm.NAMES[cur]} key" if keys.get(cur) == "saved" else "Disconnect")}</div></form>'''
    click = ""
    if claude and cur != "claude-code":
        click = ('''<form data-ai class="oneclick"><input type="hidden" name="ai" value="claude-code"><div><h3>Claude Code</h3><p class="soft">Signed in on this computer. No key, no API bill.</p></div><button class="go">Connect</button><p class="err" role="alert"></p></form>''' if agent.claude_signed_in() else
                 '''<div class="oneclick"><div><h3>Claude Code</h3><p class="soft">Found on this computer, but not signed in. Run claude in a terminal, sign in, then reload this page.</p></div></div>''')
    most = max(sum(agent.costs(br, k)) for k in agent.APIS)
    cap = [br.cfg.get("chat_budget_usd", 2.0), br.cfg.get("llm_budget_usd", 2.0)]
    names = "".join(f'''<label><input type="radio" name="ai" value="{k}" required{" checked" if k == st["ai"] else ""}><span>{n}{f"<small>key {'saved' if keys[k] == 'saved' else 'found'}</small>" if keys[k] else ""}</span></label>''' for k, n in llm.NAMES.items())
    fold = bool(click) and not cur and st["ai"] not in agent.APIS  # one choice at a time
    key = f'''<form data-ai>{"" if fold else "<h3>Use an API key</h3>"}<fieldset class="provs"><legend class="sr">Provider</legend>{names}</fieldset>
<label>Key<input type="password" name="key" placeholder="{"Leave empty to use the saved one" if any(keys.values()) else "Paste it here"}" autocomplete="off" spellcheck="false"></label>
<p class="soft cap">Connecting costs up to about {usd(most)}. The app makes no new calls after ${cap[0]:.2f} for the chat and ${cap[1]:.2f} for ranking. Keys were only tested with a pretend provider so far, not a real account.</p><p class="err" role="alert"></p>
<div class="acts"><button class="{"plain" if click or cur else "go"}">Connect</button>{"".join(off(k, f"Remove the {llm.NAMES[k]} key") for k in agent.APIS if keys[k] == "saved" and k != cur)}</div></form>'''
    links = ", ".join(f'<a href="{u}" target="_blank" rel="noreferrer">{llm.NAMES[k]}</a>' for k, u in KEYS.items())
    more = f'''<details class="more"><summary>Where to get a key, and what is sent</summary><p class="soft">Get a key from {links}. {KEEP}</p>
<p class="soft">The AI is sent your questions, the idea list, and the rows and passages it looks up. Google may use what is sent with a free Gemini key to improve its products.</p>
<p class="soft">Connecting asks one real question about your data. Only Claude Code has done that with a real account.</p></details>'''
    if cur:
        return f'''{bad}{now}<details class="more"><summary>Use another AI</summary>{click}{key}<h3>Or your own AI agent</h3><p class="soft">Disconnect the AI above, then give your agent this line.</p>{agent_line("ownask")}{more}</details>'''
    if fold:
        return f'{bad}{click}<details class="more"><summary>Use an API key instead</summary>{key}{more}</details>'
    return f"{bad}{click}{key}{more}"


def usd(x):
    """Whole cents, rounded up: a cost must not look smaller than it is."""
    return f"${math.ceil(x * 100) / 100:.2f}"


def found(br):
    """What was read so far, in a few words."""
    n = [(len(br.w["experiments"]), "past test"), (len(br.w["ideas"]) + len(br.unplaced), "idea"), (len(br.docs), "document part")]
    return ", ".join(f"{k} {w}{'s' * (k != 1)}" for k, w in n if k)


def connections(br, busy=False):
    """Setup on the first day, the same three steps as settings later."""
    tables = [n for n, _ in br.db.schema if n not in ("ideas", "past_tests", "releases", "reach", "suggestions")]
    db_set, st = br.cfg["sources"].get("database"), agent.status(br.cfg)
    db_text = (f"{len(tables)} table{'s' * (len(tables) != 1)}: {', '.join(tables[:4])}" if br.db_ok else "It does not open right now" if db_set else
               "Skipped. The AI cannot look up numbers for you" if br.cfg.get("skip_database") else "So the AI can look up your numbers")
    steps = [("tests", "Past experiments", found(br) or "What you tested before and how it ended", bool(len(br.w["experiments"])), None, tests_step(br)),
             ("database", "Database", db_text, br.db_ok or bool(br.cfg.get("skip_database")) and not db_set, None if br.db_ok else "Skipped", database_step(br)),
             ("ai", "Your AI", f"{agent.AIS[st['ai']]}, last answered {st['ok']}" if st["ok"] else "It ranks your ideas and answers in the chat", st["connected"], None, ai_step(br))]
    todo = next((s[0] for s in steps if not s[3]), None)
    rows = "".join(f'''<details class="row" id="{i}"{" open" if i == todo else ""}><summary><span class="rk">{n}</span><span class="rt"><span class="tname">{t}</span><span class="tmeta">{esc(sub)}</span></span>
<span class="chips"><span class="stat {"off" if word or not ok else "ok"}">{(word or "Connected") if ok else "Not connected"}</span></span><span class="cv" aria-hidden="true"></span></summary><div class="in">{inner}</div></details>''' for n, (i, t, sub, ok, word, inner) in enumerate(steps, 1))
    if not br.ready:
        body = f'''<h1>Connect three things to start</h1><p class="sub">Past experiments, a database and an AI. Copies stay on this computer.</p>{problems(br)}
<section class="card selfdo"><h2>Give this line to your AI agent</h2><p>Claude Code, Codex, Cursor, Antigravity or another one. It sets up everything and asks you what it needs.</p>{agent_line("agentask")}</section>
<h2 class="bandh">Or do it here</h2><div class="list steps3">{rows}</div>'''
        return shell(br, "Set up", "/connections", body, busy=busy)
    cmd = f"claude mcp add experiments -- {shq(sys.executable)} {shq(os.path.join(HERE, 'mcp_server.py'))}"
    other = json.dumps({"mcpServers": {"experiments": {"command": sys.executable, "args": [os.path.join(HERE, "mcp_server.py")]}}}, indent=1)
    more = "".join(connector(br, n) for n in FORMS if n != "growthbook")
    body = f'''<h1>Connections</h1><p class="sub">Everything is only read, and copies stay on this computer.</p>{problems(br)}<div class="list steps3">{rows}</div>
<div class="acts top-acts"><a class="go" href="/">See what to test next</a></div>
<h2 class="bandh">Read more of what your team wrote</h2><p class="soft">Each needs an address and a token from that tool, once.</p><div class="srcs">{more}</div>
<h2 class="bandh">Ask from your own AI chat</h2><section class="card"><p>Your AI agent gets the same tools as the chat here, with Advise and Propose. For Claude Code, run this once:</p>
<div class="code"><code id="mcp">{esc(cmd)}</code><button class="plain" data-copy="mcp">Copy</button></div>
<details class="more"><summary>Cursor, Claude Desktop and others</summary><div class="code"><pre id="mcpj">{esc(other)}</pre><button class="plain" data-copy="mcpj">Copy</button></div></details></section>'''
    return shell(br, "Connections", "/connections", body, busy=busy)


def ai_state(cfg):
    """The line on top of the chat: what really happened the last time this AI was asked."""
    st = agent.status(cfg)
    if not st["ok"]:
        return '<i class="dot off"></i>Not connected. <a href="/connections#ai">Connect your AI</a>'
    name = agent.AIS[st["ai"]]
    if st["ai"] == "own-agent":
        return f'<i class="dot"></i>{name} ranks here. Ask it in its own chat'
    if st["error"]:
        return f'<i class="dot bad"></i>{name} is not answering. <a href="/connections#ai">Fix it</a>'
    return f'<i class="dot"></i>{name}, connected'


KEEP = ("It is saved in your Mac's Keychain once it works, never in a file." if sys.platform == "darwin" else
        f"Only a Mac can save it for you. Here, set {', '.join(sources.TOKENS[k] for k in llm.NAMES)} before you start the app and leave the key empty.")
KEYS = {"anthropic": "https://platform.claude.com/settings/keys", "openai": "https://platform.openai.com/api-keys", "gemini": "https://aistudio.google.com/apikey", "deepseek": "https://platform.deepseek.com/api_keys"}


def shq(s):
    return s if re.fullmatch(r"[\w@%+=:,./-]+", s) else "'" + s.replace("'", "'\\''") + "'"


def connector(br, n):
    title, what, fields, tip = FORMS[n]
    got, cfg, tok = br.synced.get(n), br.cfg["sources"].get(n, {}), sources.TOKENS[n]
    count = ", ".join(f"{len(got.get(k) or [])} {w}" for k, w in (("experiments", "past tests"), ("ideas", "ideas"), ("docs", "documents")) if got.get(k)) if got else ""
    inputs = "".join(f'<label>{l}<input name="{f}" value="{esc(cfg.get(f, v))}" placeholder="{esc(h)}" {"" if f == "metric" else "required"} autocomplete="off" spellcheck="false"></label>' for f, l, v, h in fields)
    off = f'<button type="button" class="plain" data-disconnect="{n}">Disconnect</button>' if got else ""
    return f'''<div class="src"><div class="sh"><div><h3>{title}</h3><p>{what}</p></div>{'<span class="stat ok">Connected</span>' if got else ""}</div>{f'<p class="got">{esc(count or "Nothing found")}, read {esc(got["at"])}. {esc(got.get("note", ""))}</p>' if got else ""}
<details class="more"><summary>{"Change or read again" if got else f"Connect {title}"}</summary><form data-source="{n}">{inputs}<p class="soft">{esc(tip)}</p>
<label>Token<input type="password" name="token" placeholder="{"Leave empty to keep the saved one" if got else "Paste it here once"}" autocomplete="off" spellcheck="false"></label>
<p class="tok">It goes into your Mac's Keychain, not into a file. Not on a Mac? Set {tok} before you start the app and leave this empty.</p><p class="err" role="alert"></p>
<div class="acts"><button class="go">{"Read again" if got else "Connect"}</button>{off}</div></form></details></div>'''
