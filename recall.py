"""What the team already did, and the two answers built on it: Advise ("did we run this before?") and Propose ("give me something new").

The AI searches and judges. The code checks: an answer that names a test, idea, release or quote that does not exist is
sent back to the AI with the reason, the verdict follows from what it found, and every measured number is printed from the data.
"""
import math
import re

import evidence
import proposer

STR, IDS = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
QUOTES = {"type": "array", "items": {"type": "object", "properties": {"quote": STR | {"description": "the exact words from a document, under 25 words"}, "fit": {"type": "string", "enum": ["for", "against"]}}, "required": ["quote", "fit"]},
          "description": "only passages that speak for or against this change; leave empty if there are none"}
SEARCH = {"name": "search_past", "description": "Search everything the team did or listed: past tests with their results, ideas not tested yet, and releases. It matches words, not meaning, so pass several phrasings: other names for the same change, the part of the page, what it should do to the visitor.",
          "input_schema": {"type": "object", "properties": {"phrasings": IDS | {"description": "4 to 8 short phrasings"}}, "required": ["phrasings"]}}
ADVISE = {"name": "advise", "description": "Hand in the answer to 'did we run this before, and what do you think?'. Search first. The app checks every source and says what is wrong, or returns the finished answer.",
          "input_schema": {"type": "object", "properties": {
              "idea": STR | {"description": "their idea in one short line"},
              "same": IDS | {"description": "ids of tests, ideas or releases that are the same change on the same page"},
              "close": IDS | {"description": "ids of different changes that would work on visitors for the same reason, or the same change on another page. At most 5"},
              "quotes": QUOTES, "think": STR | {"description": "your opinion in at most 60 plain words, built only on those sources: go, change it or drop it, and why. No percentages: the app prints the results"},
              "sure": {"type": "string", "enum": ["high", "medium", "low"]}, "sure_why": STR | {"description": "under 20 words: what makes you sure or unsure"}},
              "required": ["idea", "same", "close", "quotes", "think", "sure", "sure_why"]}}
PROPOSE = {"name": "propose", "description": "Hand in ONE new experiment. Search first. The app refuses a repeat, checks every source, works out the size and returns the finished proposal. It does not save it.",
           "input_schema": {"type": "object", "properties": {
               "title": STR | {"description": "short, like a title in their test log"}, "change": STR | {"description": "one sentence: what visitors will see"},
               "page": STR, "audience": STR | {"description": "'all' or a known audience"},
               "related_tests": IDS | {"description": "past tests that work on visitors for the same reason, winners and losers"},
               "closest": {"type": "array", "items": {"type": "object", "properties": {"id": STR, "difference": STR}, "required": ["id", "difference"]}, "description": "the nearest past tests, ideas and releases, and in a few words how this one is different"},
               "quotes": QUOTES, "why": STR | {"description": "under 40 words, no percentages"}, "against": STR | {"description": "the best reason not to do it, under 30 words, no percentages"}},
               "required": ["title", "change", "page", "audience", "related_tests", "closest", "quotes", "why", "against"]}}


# ---------- the memory ----------

def records(b):
    """Past tests, listed ideas and releases as one list. A release has no id of its own, so it gets its line number."""
    w = b.w
    out = [{"id": e.id, "kind": "test", "title": str(e.title), "page": e.surface, "audience": e.segment, "from": str(e.start)[:10], "to": str(e.end)[:10],
            "result": e.verdict if e.verdict in ("won", "lost") else "inconclusive", "lift": round(e.lift, 4), "range": [round(e.ci_low, 4), round(e.ci_high, 4)]} for e in w["experiments"].itertuples()]
    rows = list(w["ideas"].to_dict("records")) + b.unplaced
    out += [{"id": str(i["id"]), "kind": "idea", "title": i["title"], "page": i["surface"], "audience": i["segment"], "result": "on the list, not tested"} for i in rows]
    return out + [{"id": f"R{n:02}", "kind": "release", "title": str(r.change), "to": str(r.date)[:10], "result": "live"} for n, r in enumerate(w["shipped"].itertuples(), 1)]


def search(b, phrasings, n=10):
    """The records that share the rarest words with any of the phrasings."""
    if isinstance(phrasings, str):
        phrasings = [phrasings]
    recs = records(b)
    bags = [proposer.words(f"{r['title']} {r.get('page', '')}") for r in recs]
    idf = {w: math.log(1 + len(bags) / sum(w in x for x in bags)) for w in set().union(*bags)} if bags else {}
    asks = [proposer.words(str(p)) for p in phrasings]
    pts = [max((sum(idf[w] for w in a & x) for a in asks), default=0) for x in bags]
    hits = sorted((i for i in range(len(recs)) if pts[i] > 0), key=lambda i: -pts[i])[:n]
    count = lambda k: sum(r["kind"] == k for r in recs)
    return {"matches": [recs[i] for i in hits], "searched": f"{count('test')} past tests, {count('idea')} ideas, {count('release')} releases",
            "note": "Word matches only: most may have nothing to do with the question, and a match in other words can be missing. Try other phrasings."}


# ---------- checks ----------

def squash(s):
    return " ".join(str(s).lower().split())


def line(s):
    return " ".join(str(s or "").replace("\u2014", ", ").split())


def sources(b, ids):
    known = {r["id"]: r for r in records(b)}
    ids = list(dict.fromkeys(str(i) for i in ids))
    if bad := [i for i in ids if i not in known]:
        raise ValueError(f"No such source: {', '.join(bad)}. Use only ids that search_past returned.")
    return [known[i] for i in ids]


def quoted(b, quotes):
    out = []
    for q in quotes or []:
        text = line(q["quote"]).strip("\"'\u201c\u201d ")
        d = next((d for d in b.docs if len(text.split()) > 2 and squash(text) in squash(d["text"])), None)
        if not d:
            raise ValueError(f"Not in any document: \"{text[:120]}\". Copy the exact words, at least three, or leave the quote out.")
        out.append({"quote": text, "fit": "against" if q.get("fit") == "against" else "for", "title": d["title"], "source": d["source"]})
    return out


def prose(b, text, allowed, seen):
    """Free text may only name sources that were checked, and no percentage that is not in them: measured numbers come from the data."""
    text = line(text)
    shapes = {re.sub(r"\d+", "#", r["id"]) for r in records(b)}
    named = {w for w in re.findall(r"\b[A-Za-z]+-?\d+\b", text) if re.sub(r"\d+", "#", w) in shapes}
    if bad := sorted(named - {r["id"] for r in allowed}):
        raise ValueError(f"No such source: {', '.join(bad)} is in your text but not among the sources you handed in.")
    per = lambda s: set(re.findall(r"\d+(?:\.\d+)?(?= ?(?:%|percent))", s))
    if extra := per(text) - per(" ".join(seen)):
        raise ValueError(f"Leave the percentages out of your text ({', '.join(sorted(extra))}): the app prints the measured results next to it.")
    return text


NOTHING = "Nothing in your past tests, ideas, releases or documents is about this, so there is no evidence to judge it on."


def advise(b, a):
    same, close = sources(b, a.get("same") or []), sources(b, a.get("close") or [])
    close = [r for r in close if r not in same][:5]
    quotes = quoted(b, a.get("quotes"))
    kinds = {r["kind"] for r in same}
    out = {"idea": line(a["idea"])[:200], "same": same, "close": close, "quotes": quotes, "sure": None, "sure_why": "",
           "verdict": "tested" if "test" in kinds else "live" if "release" in kinds else "listed" if kinds else "close" if close else "new"}
    if not (same or close or quotes):
        return out | {"think": NOTHING}  # no source, so no opinion either
    if a.get("sure") not in ("high", "medium", "low"):
        raise ValueError("sure must be high, medium or low")
    seen = [a["idea"], *(r["title"] for r in same + close), *(q["quote"] for q in quotes)]
    return out | {"think": prose(b, a["think"], same + close, seen), "sure": a["sure"], "sure_why": prose(b, a.get("sure_why", ""), same + close, seen)}


def propose(b, a):
    title, change = line(a["title"])[:140], line(a["change"])
    if not title:
        raise ValueError("the experiment needs a title")
    recs, mine = records(b), proposer.words(title)
    if not mine:
        raise ValueError("the title needs words that say what changes")
    for r in recs:
        w = proposer.words(r["title"])
        if w and len(mine & w) / len(mine | w) >= 0.5 and r.get("page") in (None, "", a["page"]):
            raise ValueError(f"That is a repeat of {r['id']}, {r['title']} ({r['result']}). Propose something else.")
    told = {str(c["id"]): line(c["difference"]) for c in a.get("closest") or []}
    closest, tests = sources(b, told), sources(b, a.get("related_tests") or [])
    if bad := [r["id"] for r in tests if r["kind"] != "test"]:
        raise ValueError(f"related_tests takes past tests only, not {', '.join(bad)}")
    near = [r for r in search(b, [title], 3)["matches"] if len(mine & proposer.words(r["title"])) > 1 and r["id"] not in told]
    if near:
        raise ValueError("Say in `closest` how it differs from " + "; ".join(f"{r['id']} {r['title']}" for r in near) + ". If it does not, propose something else.")
    quotes = quoted(b, a.get("quotes"))
    size = b.size(a["page"], a.get("audience") or "all", [r["id"] for r in tests])
    if tests and size["guess_lift"][1] <= 0:
        raise ValueError("The past tests you rest it on point to a loss. Propose something else.")
    allowed, seen = tests + closest, [title, change, *(r["title"] for r in tests + closest), *(q["quote"] for q in quotes)]
    eo = size["guess_extra_orders_week"]
    return {"title": title, "change": change, "page": a["page"], "audience": a.get("audience") or "all", "tests": tests, "quotes": quotes,
            "closest": [r | {"difference": told[r["id"]]} for r in closest], "why": prose(b, a["why"], allowed, seen), "against": prose(b, a["against"], allowed, seen),
            "orders": eo, "weeks": size["weeks_to_test"], "share": b.share({"estimate": {"extra_orders_week": eo}})}


# ---------- the same answer as plain text: for the terminal, and for the rest of the conversation ----------

HEAD = {"tested": "Yes, you ran this before.", "live": "This is already live.", "listed": "Not tested. It is already on your list of ideas.", "close": "Not this one, but something close.", "new": "Nothing like it was found."}


def result(r):
    pc = lambda x: f"{x:+.1%}"
    return f"{r['result']}, {pc(r['lift'])} orders per visitor (95% range {pc(r['range'][0])} to {pc(r['range'][1])}), {r['audience']} visitors, {r['from']} to {r['to']}" if r["kind"] == "test" else r["result"] + (f" since {r['to']}" if r["kind"] == "release" else "")


def plain(mode, c):
    show = lambda rows: [f"- {r['id']} {r['title']}: {result(r)}" + (f". Different: {r['difference']}" if r.get("difference") else "") for r in rows]
    quotes = [f"- {q['title']}, {'against' if q['fit'] == 'against' else 'for'}: \"{q['quote']}\"" for q in c["quotes"]]
    part = lambda head, rows: [f"\n{head}", *rows] if rows else []
    if mode == "advise":
        return "\n".join([HEAD[c["verdict"]], *part("The same change:", show(c["same"])), *part("Close to it:", show(c["close"])), *part("Your documents:", quotes), f"\n{c['think']}"]
                         + ([f"\nSure: {c['sure']}. {c['sure_why']}"] if c["sure"] else []))
    lo, mid, hi = c["orders"]
    return "\n".join([f"{c['title']} ({c['page']} page, {c['audience']} visitors)", c["change"], f"\nWhy: {c['why']}", f"Against it: {c['against']}",
                      f"\nGuess: {mid:+.0f} orders a week, between {lo:+.0f} and {hi:+.0f}. {c['weeks']} weeks to test.",
                      *part("It rests on:", show(c["tests"]) or ["- no past test is like it, so the guess starts at zero"]), *part("Closest to it:", show(c["closest"])), *part("Your documents:", quotes)])
