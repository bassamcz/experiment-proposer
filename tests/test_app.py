import base64
import http.client
import json
import threading
import types

import pytest

import agent
import app
import brain
import llm
import page


def test_pages_render_and_escape_data(home):
    b = brain.Brain()
    b.briefs[0] = b.briefs[0] | {"title": "<script>x</script>"}
    for html in (page.home(b), page.detail(b, b.briefs[0]), page.connections(b)):
        assert "<script>x</script>" not in html and "\u2014" not in html and "\u2013" not in html
    assert "best guess" in page.home(b) and "Blue is measured" in page.detail(b, b.briefs[0])
    for x in b.briefs:
        assert "nan" not in page.detail(b, x).lower().replace("finance", "")


def test_prompt_labels_the_estimate_and_asks_for_approval():
    p = page.ai_prompt(brain.Brain().briefs[0])
    assert "Estimate (a guess" in p and "Nothing runs until I approve" in p


def test_decisions_are_saved_served_and_undone():
    first = app.current().briefs[0]["id"]
    app.decide({"id": first, "status": "approved"})
    assert app.briefs_json()[0]["decision"]["status"] == "approved" and "Undo approval" in page.home(app.current())
    app.decide({"id": first, "status": "waiting"})
    assert app.briefs_json()[0]["decision"]["status"] == "waiting"
    with pytest.raises(ValueError):
        app.decide({"id": "nope", "status": "approved"})


def test_goal_is_checked_and_moves_the_share():
    a = {"metric": "revenue a week", "now": "1000", "target": "5000", "by": "2027-06-30", "per_order": "86", "note": ""}
    app.goal(a)
    b = app.current()
    s = b.share(b.briefs[0])
    assert s["mid"] == pytest.approx(b.briefs[0]["estimate"]["extra_orders_week"][1] * 86) and s["gap_share"] == pytest.approx(s["mid"] / 4000)
    for bad in ({"target": "900"}, {"by": "soon"}, {"now": "nan"}, {"metric": " "}, {"per_order": "inf"}):
        with pytest.raises(ValueError):
            app.goal(a | bad)


def test_upload_rejects_bad_files_and_reads_good_ones():
    send = lambda name, data: app.upload({"name": name, "data": base64.b64encode(data).decode()})
    for name, data in (("x.exe", b"x"), ("a.pptx", b"not a zip"), ("empty.md", b" ")):
        with pytest.raises(ValueError):
            send(name, data)
    send("../../notes.md", b"# Rules\nNever touch the footer.")
    assert brain.os.listdir(brain.home("files")) == ["notes.md"]
    assert app.current().search("footer")[0]["title"] == "notes.md, Rules"
    app.remove({"name": "notes.md"})
    assert not app.current().search("footer")


@pytest.fixture
def server():
    s = app.Server(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def ask(port, method, path, body=None, **head):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request(method, path, body, {"Content-Type": "application/json", **head})
    r = c.getresponse()
    return r.status, r.read().decode()


def test_only_this_machine_can_use_it(server):
    assert ask(server, "GET", "/", Host="evil.example")[0] == 403
    assert ask(server, "POST", "/api/run", "{}", **{"Content-Type": "text/plain"})[0] == 415
    assert ask(server, "POST", "/api/goal", "[]")[0] == 400
    assert ask(server, "GET", "/experiment/../../etc/passwd")[0] == 404
    for path in ("/", "/experiment/I09", "/connections", "/style.css", "/app.js", "/api/briefs"):
        assert ask(server, "GET", path)[0] == 200


def test_a_fresh_start_asks_for_three_things_and_ranks_nothing(fresh, server, monkeypatch):
    monkeypatch.setattr(agent, "key_for", lambda n: False)
    monkeypatch.setattr(agent, "claude_code", lambda *a: pytest.fail("no AI may be asked before it is connected"))
    monkeypatch.setattr(agent, "ask_claude_code", lambda *a: pytest.fail("no AI may be asked before it is connected"))
    monkeypatch.setattr(agent.shutil, "which", lambda n: "/bin/claude")  # on this computer, but never tested
    home = lambda: ask(server, "GET", "/")[0]
    say = lambda: json.loads(ask(server, "POST", "/api/chat", json.dumps({"messages": [{"role": "user", "text": "hi"}]}))[1].splitlines()[0])
    html = ask(server, "GET", "/connections")[1]
    assert home() == 302 and html.count(">Not connected<") == 3 and "Not connected. <a" in html and json.loads(ask(server, "GET", "/api/briefs")[1]) == []
    assert "No AI is connected" in say()["text"]
    for n in ("past-tests", "ideas"):
        app.upload({"name": f"{n}.csv", "data": base64.b64encode(open(f"samples/sample-{n}.csv", "rb").read()).decode()})
    brain.Brain(live=True)  # past tests alone: still not ready, so still nothing is sent
    assert home() == 302 and ask(server, "GET", "/experiment/I09")[0] == 404 and agent.overview(app.current())["suggestions"] == []
    app.connect({"source": "database", "settings": {"target": "samples/database"}})
    assert home() == 302 and ask(server, "GET", "/connections")[1].count(">Connected<") == 2
    monkeypatch.setattr(agent, "claude_code", lambda b, m: pretend_test(b, m))
    app.connect_ai({"ai": "claude-code"})
    assert home() == 200 and "connected" in page.ai_state(brain.load_config()) and app.briefs_json()
    app.disconnect({"source": "database"})
    assert home() == 200  # leaving the database out later does not send anyone back


def pretend_test(b, m, off=0):
    sql = m[0]["text"].split("once with: ")[1].split(". Then")[0]
    r = b.db.query(sql)
    yield {"type": "step", "tool": "run_sql", "ok": True, "input": {}, "result": r}
    yield {"type": "text", "text": str(r["rows"][0][0] + off)}


def test_an_ai_counts_as_connected_only_after_it_read_the_data(fresh, monkeypatch):
    b = brain.Brain()
    monkeypatch.setattr(agent.shutil, "which", lambda n: "/bin/claude")
    for talk in (lambda b, m: iter([{"type": "text", "text": "Connected!"}]), lambda b, m: pretend_test(b, m, off=1), lambda b, m: (_ for _ in ()).throw(RuntimeError("Please run /login"))):
        monkeypatch.setattr(agent, "claude_code", talk)
        with pytest.raises(ValueError, match="could not read|/login"):
            agent.connect(b, "claude-code")
        assert "Not connected" in page.ai_state(brain.load_config())
    monkeypatch.setattr(agent, "claude_code", pretend_test)
    agent.connect(b, "claude-code")
    assert "connected" in page.ai_state(brain.load_config()) and "Not connected" not in page.ai_state(brain.load_config())
    monkeypatch.setattr(agent, "claude_code", lambda b, m: (_ for _ in ()).throw(RuntimeError("Please run /login")))
    b = brain.Brain()
    assert "/login" in list(agent.chat(b, [{"role": "user", "text": "hi"}]))[0]["text"]  # it broke later: say so, and recover
    assert "is not answering" in page.ai_state(b.cfg) and "/login" in page.connections(b)
    monkeypatch.setattr(agent, "claude_code", lambda b, m: iter([{"type": "text", "text": "hi"}]))
    list(agent.chat(b, [{"role": "user", "text": "hi"}]))
    assert "not answering" not in page.ai_state(b.cfg)


def test_check_says_what_is_missing_and_finishes_the_setup(fresh, monkeypatch, capsys):
    monkeypatch.setattr(agent, "key_for", lambda n: False)
    assert app.check() == 1 and capsys.readouterr().out.count("MISSING") == 3
    (fresh / "none.yaml").write_text("data_dir: worlds/holdout-101\nskip_database: true\nai: claude-code\njudge: rules\n")
    monkeypatch.setattr(agent, "claude_code", pretend_test)
    assert app.check() == 0 and "Ready" in capsys.readouterr().out and brain.Brain().ready


def test_a_reason_that_argues_against_its_own_tests_is_not_shown(monkeypatch):
    for mid, shown in ((-0.02, False), (0.02, True)):
        monkeypatch.setattr(brain.proposer, "judge_llm", lambda w, live: [{"id": i, "related": ["E10", "E05"] if i == "I07" else [], "lift_mid": mid, "why": "No direct evidence." if i == "I07" else ""} for i in w["ideas"].id])
        b = brain.Brain()
        html = page.home(b)
        assert b.brief("I07")["lift_mid"] > 0 and ("No direct evidence" in html) == shown and "Based on E10" in html


def test_a_csv_without_the_right_columns_is_explained(fresh):
    os_dir = brain.home("files")
    brain.os.makedirs(os_dir)
    open(brain.home("files", "export.csv"), "w").write("id,title,start,end,winner\n1,Red,2026-01-01,2026-01-09,yes\n")
    html = page.connections(brain.Brain())
    assert "export.csv is not a list of past tests yet" in html and "users_control" in html


# ---------- the API chat loop, with a pretend model ----------

def block(**k):
    return types.SimpleNamespace(**k)


def pretend(monkeypatch, *replies):
    """A client that answers with the given content lists and records what it was sent."""
    seen, left = [], list(replies)

    def create(**k):
        seen.append(json.loads(json.dumps(k, default=lambda o: getattr(o, "__dict__", str(o)))))
        return block(content=left.pop(0), usage=block(input_tokens=1000, output_tokens=100))
    monkeypatch.setattr(llm, "_client", lambda *_: block(messages=block(create=create)))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    return seen


def test_chat_runs_tools_returns_errors_to_the_model_and_counts_spend(monkeypatch):
    seen = pretend(monkeypatch, [block(type="tool_use", id="1", name="run_sql", input={"sql": "drop table ideas"}), block(type="tool_use", id="2", name="run_sql", input={"sql": "select count(*) n from past_tests"})],
                   [block(type="text", text="There are 22.")])
    b = brain.Brain()
    ev = list(agent.chat(b, [{"role": "user", "text": "how many tests?"}], about="I09"))
    assert [e["type"] for e in ev] == ["step", "step", "text", "done"] and not ev[0]["ok"] and ev[1]["result"]["rows"] == [[22]]
    back = seen[1]["messages"][-1]["content"]
    assert back[0]["is_error"] and "SELECT" in back[0]["content"] and "I09" in seen[0]["messages"][0]["content"]
    assert brain.read_json(brain.home("chat_spend.json"), {})["claude-sonnet-5-5"] == pytest.approx(2 * (1000 * 2 + 100 * 10) / 1e6)
    b.cfg["chat_budget_usd"] = 0.001
    assert "budget" in list(agent.chat(b, [{"role": "user", "text": "again"}]))[0]["text"]


def test_own_data_is_judged_once_cached_outside_the_repo_and_survives_no_ai(home, monkeypatch):
    import shutil
    shutil.copytree("worlds/holdout-101", home / "mine")
    (home / "none.yaml").write_text(f"data_dir: {home / 'mine'}\nai_tested: anthropic\nskip_database: true\n")
    (home / "home" / "llm_cache.json").unlink()
    before = open("results/llm_cache.json").read()
    b = brain.Brain(live=True)  # no AI connected: rules, not a crash
    assert b.judge == "rules" and b.briefs
    reply = json.dumps([{"id": "I01", "related": ["E02"], "duplicate_of": "", "shipped": False, "lift_low": 0.0, "lift_mid": 0.02, "lift_high": 0.04, "why": "a \u2014 b"}])
    seen = pretend(monkeypatch, [block(type="text", text=reply)])
    assert brain.Brain(live=True).judge == "claude-sonnet-5-5" and len(seen) == 1
    b = brain.Brain()
    assert b.judge == "claude-sonnet-5-5" and len(seen) == 1 and open("results/llm_cache.json").read() == before
    assert "\u2014" not in json.dumps([x["estimate"]["why"] for x in b.briefs], ensure_ascii=False)


def test_a_document_note_needs_a_real_quote(monkeypatch):
    b = brain.Brain()
    doc = next(d for d in b.docs if "Rules for the site" in d["title"])
    rows = [{"id": "I09", "fit": "for", "note": "n", "doc": doc["id"], "quote": "this was never written there"},
            {"id": "I08", "fit": "for", "note": "n", "doc": doc["id"], "quote": "Email is our cheapest channel"}, {"id": "I15", "fit": "for", "note": "n", "doc": "gone", "quote": "x"}]
    monkeypatch.setattr(agent, "pick", lambda c: ("claude-code", "claude-code"))
    monkeypatch.setattr(agent, "ask_claude_code", lambda p: json.dumps(rows))
    b.docs = b.docs[:-1]  # another question than the saved one
    assert list(agent.review(b, live=True)) == ["I08"]
    b.briefs = [b.briefs[0] | {"id": "N01", "title": "New"}] + b.briefs  # a new idea keeps the old notes and asks only about itself
    assert list(agent.review(b)) == ["I08"] and b.unread == 1


def test_yes_add_it_carries_the_agreed_sizing_and_a_failed_connect_keeps_the_old_one(server, monkeypatch):
    sent = []
    monkeypatch.setattr(agent, "chat", lambda b, m, about=None: sent.extend(m) or iter([{"type": "done"}]))
    ask(server, "POST", "/api/chat", json.dumps({"messages": [{"role": "user", "text": "idea?"}, {"role": "assistant", "text": "This one.", "sized": [{"page": "cart", "related_tests": ["E13"]}]}, {"role": "user", "text": "Yes"}]}))
    assert '"E13"' in sent[1]["text"] and "save_idea" in sent[1]["text"]
    brain.save_settings({"sources": {"growthbook": {"url": "https://old.example"}}})
    with pytest.raises(ValueError, match="No token|refused|reach"):
        monkeypatch.setattr(app.sources, "token", lambda *_: (_ for _ in ()).throw(ValueError("No token found.")))
        app.connect({"source": "growthbook", "settings": {"url": "https://new.example"}})
    assert brain.load_config()["sources"]["growthbook"]["url"] == "https://old.example"


def test_chance_of_a_clear_result_matches_a_simulation():
    import numpy as np
    b = brain.Brain().brief("I09")
    n, p, lift = round(b["evidence"]["weekly_sessions"] * page.weeks(b) / 2), b["evidence"]["conversion"], b["estimate"]["lift"][1]
    rng = np.random.default_rng(1)
    c, v = rng.binomial(n, p, 20000) / n, rng.binomial(n, p * (1 + lift), 20000) / n
    won = (v - c) / np.sqrt((c + v) / 2 * (1 - (c + v) / 2) * 2 / n) > 1.96
    assert page.clear_chance(b) == pytest.approx(won.mean(), abs=0.03)
