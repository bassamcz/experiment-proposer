"""Advise and Propose: the code decides what may be shown, whatever the AI says. No AI is called."""
import json
import types

import pytest

import advise_eval
import agent
import app
import brain
import page
import recall


def ask(**k):
    return {"idea": "buy without an account", "same": [], "close": [], "quotes": [], "think": "Try it.", "sure": "low", "sure_why": "little to go on"} | k


def new(**k):
    return {"title": "Pay in three parts", "change": "The cart offers three payments.", "page": "cart", "audience": "all", "related_tests": ["E03"], "closest": [], "quotes": [], "why": "It lowers the bar.", "against": "It may cost fees."} | k


def test_search_finds_tests_ideas_and_releases_and_says_what_it_looked_through():
    b = brain.Brain()
    got = recall.search(b, ["guest checkout", "buy without an account"])
    assert got["matches"][0]["id"] == "E03" and got["matches"][0]["result"] in ("won", "lost", "inconclusive")
    assert "22 past tests" in got["searched"] and not recall.search(b, ["zzz"])["matches"]
    release = next(r for r in recall.records(b) if r["kind"] == "release")
    assert release["id"] in [m["id"] for m in recall.search(b, [release["title"]])["matches"]]


def test_advise_refuses_sources_that_do_not_exist():
    b = brain.Brain()
    for bad, why in ((ask(same=["E99"]), "No such source: E99"), (ask(close=["E03"], think="E98 says so."), "E98"), (ask(close=["E03"], think="It won 40% more."), "percentages"),
                     (ask(quotes=[{"quote": "we love countdown timers very much", "fit": "for"}]), "Not in any document")):
        with pytest.raises(ValueError, match=why):
            recall.advise(b, bad)


def test_the_verdict_follows_from_the_sources_and_the_numbers_from_the_data():
    b = brain.Brain()
    got = recall.advise(b, ask(same=["E03"], quotes=[{"quote": "No countdown timers", "fit": "against"}]))
    e = next(e for e in b.w["experiments"].itertuples() if e.id == "E03")
    assert got["verdict"] == "tested" and got["same"][0]["lift"] == round(e.lift, 4) and got["quotes"][0]["title"].startswith("sample-strategy")
    assert recall.advise(b, ask(close=["E03"]))["verdict"] == "close" and "E03" in recall.plain("advise", got)


def test_nothing_found_means_no_opinion():
    got = recall.advise(brain.Brain(), ask(think="Great idea, go!", sure="high"))
    assert got["verdict"] == "new" and got["sure"] is None and "Great" not in recall.plain("advise", got)


def test_propose_refuses_repeats_and_sizes_with_the_code():
    b = brain.Brain()
    for r in (next(r for r in recall.records(b) if r["kind"] == k) for k in ("test", "idea", "release")):
        with pytest.raises(ValueError, match="repeat of"):
            recall.propose(b, new(title=r["title"], page=r.get("page") or "cart"))
    for bad, why in ((new(related_tests=["I01"]), "past tests only"), (new(related_tests=["E77"]), "No such source"), (new(title=" "), "title"), (new(page="nowhere"), "no traffic numbers")):
        with pytest.raises(ValueError, match=why):
            recall.propose(b, bad)
    won = [e.id for e in b.w["experiments"].itertuples() if e.verdict == "won"][:2]
    got = recall.propose(b, new(related_tests=won))
    assert got["orders"] == b.size("cart", "all", won)["guess_extra_orders_week"] and not any(x["title"] == got["title"] for x in brain.Brain().briefs)


def steps(*s):
    return lambda b, m, mode=None: iter([*({"type": "step", "tool": t, "input": a, "ok": True, "result": agent.call(b, t, a)} for t, a in s), {"type": "text", "text": "Trust me, it is fine."}, {"type": "done", "by": "x"}])


def test_only_a_checked_answer_reaches_the_person(monkeypatch):
    b, look, msg = brain.Brain(), ("search_past", {"phrasings": ["guest"]}), [{"role": "user", "text": "guest checkout?"}]
    monkeypatch.setattr(agent, "status", lambda cfg: {"ok": True, "ai": "claude-code"})
    monkeypatch.setattr(agent, "pick", lambda cfg: ("claude-code", "x"))
    for s, kinds in (((look, ("advise", ask(same=["E03"]))), ["card", "text", "done"]), ((look,), ["error"]), ((("advise", ask(same=["E03"])),), ["error"])):
        monkeypatch.setattr(agent, "claude_code", steps(*s))
        got = list(agent.chat(b, msg, mode="advise"))
        assert [e["type"] for e in got if e["type"] != "step"] == kinds and "Trust me" not in json.dumps([e for e in got if e["type"] != "step"])


def test_advise_through_an_api_key(monkeypatch):
    script = [("search_past", {"phrasings": ["guest"]}), ("save_idea", {"title": "x", "page": "cart", "related_tests": [], "why": ""}), ("advise", ask(same=["E99"])), ("advise", ask(same=["E03"])), None]
    asked = []

    def send(provider, key, **k):
        asked.append(k)
        turn = script[len(asked) - 1]
        block = types.SimpleNamespace(type="tool_use", id="t", name=turn[0], input=turn[1]) if turn else types.SimpleNamespace(type="text", text="Done.")
        return types.SimpleNamespace(content=[block], stop_reason="end_turn", usage=types.SimpleNamespace(input_tokens=1, output_tokens=1))
    monkeypatch.setattr(agent.llm, "send", send)
    got = list(agent.checked(agent.answer(brain.Brain(), [{"role": "user", "text": "no account?"}], "anthropic", agent.llm.MODELS["anthropic"], key="k", mode="advise"), "advise"))
    assert [e["ok"] for e in got if e["type"] == "step"] == [True, False, False, True] and [e["type"] for e in got[-3:]] == ["card", "text", "done"]
    assert {t["name"] for t in asked[0]["tools"]} == {t["name"] for t in agent.tools_for("advise")} and not any(b["id"].startswith("N") for b in brain.Brain().briefs)


def test_the_ai_cannot_save_in_advise_or_propose():
    assert all("save_idea" not in {t["name"] for t in agent.tools_for(m)} for m in ("advise", "propose")) and "save_idea" in {t["name"] for t in agent.tools_for()}


def test_the_add_button_and_the_past_test_page():
    i = app.add({"title": "Pay in three parts", "page": "cart", "audience": "all", "tests": ["E03"], "why": "w"})["id"]
    assert brain.Brain().brief(i)["title"] == "Pay in three parts"
    b = brain.Brain()
    t = next(t for t in b.w["experiments"].itertuples() if t.id == "E03")
    assert t.title in page.past(b, t) and "past test" in page.past(b, t)


def test_the_scorer_counts_what_it_says():
    q = advise_eval.questions("holdout")
    r, n, o = (next(x for x in q if x["kind"] == k) for k in ("repeat", "near", "outside"))
    empty = {"same": [], "close": [], "refused": []}
    good = advise_eval.score([r, n, o], {r["id"]: empty | {"same": [r["test"]]}, n["id"]: empty, o["id"]: empty})
    bad = advise_eval.score([r, n, o], {n["id"]: empty | {"same": ["E01"], "refused": ["x"]}, o["id"]: empty | {"same": ["E99"]}})
    assert good["repeat_found"] == "1/1" and good["false_repeat_near"] == "0/1" and not good["cited_sources_that_do_not_exist"]
    assert bad["repeat_found"] == "0/1" and bad["no_answer"] == 1 and bad["false_repeat_near"] == bad["false_repeat_outside"] == "1/1" and bad["cited_sources_that_do_not_exist"] == 1
