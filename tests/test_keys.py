"""The "Your AI" step against pretend providers: a real HTTP server, the app's real clients, no money."""
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import agent
import app
import brain
import llm
import mcp_server
import page
import sources

GOOD, POOR, BAD = "sk-test-GOODSECRET-1234", "sk-test-POORSECRET-1234", "sk-test-BADSECRET-1234"


def sql_in(ask):
    sql = re.search(r"once with: (.*?)\. Then", ask)
    return json.dumps({"sql": sql[1] if sql else "SELECT count(*) AS n FROM past_tests"})


def number(result):
    return str(json.loads(result)["rows"][0][0])


def messages_api(ask):
    """Claude and DeepSeek."""
    last = ask["messages"][-1]["content"]
    if not ask.get("tools"):
        content = [{"type": "text", "text": "[]"}]
    elif isinstance(last, str):
        content = [{"type": "tool_use", "id": "t1", "name": "run_sql", "input": json.loads(sql_in(last))}]
    else:
        content = [{"type": "text", "text": number(last[0]["content"])}]
    return 200, {"id": "m1", "type": "message", "role": "assistant", "model": ask["model"], "content": content,
                 "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 100}}


def refuse(message, **more):
    return 400, {"error": {"message": message, "type": "invalid_request_error", **more}}


def openai_api(ask):
    """As strict as the documented Responses API: no effort none, reasoning and the call come back before its result."""
    if ask["reasoning"]["effort"] not in ("low", "medium", "high", "xhigh") or ask["store"] is not False or "messages" in ask:
        return refuse("Unsupported value")
    items, said = ask["input"], lambda t: {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": t}]}
    if not ask.get("tools"):
        out = [said("[]")]
    elif "role" in items[-1]:
        out = [{"type": "reasoning", "id": "rs1", "encrypted_content": "thoughts", "summary": []}, {"type": "function_call", "call_id": "c1", "name": "run_sql", "arguments": sql_in(items[-1]["content"])}]
    else:
        back = [i.get("type") for i in items[-3:]]
        if back != ["reasoning", "function_call", "function_call_output"] or items[-1]["call_id"] != "c1":
            return refuse("No tool call found for function call output")
        out = [said(number(items[-1]["output"]))]
    assert all(t["type"] == "function" and "parameters" in t for t in ask.get("tools", []))
    return 200, {"status": "completed", "output": out, "usage": {"input_tokens": 1000, "output_tokens": 100}}


def gemini_api(ask):
    """As strict as the documented compatible Chat Completions: the thought signature has to come back."""
    if ask["reasoning_effort"] == "none":
        return refuse("Thinking cannot be turned off")
    talk = ask["messages"]
    if not ask.get("tools"):
        msg = {"role": "assistant", "content": "[]"}
    elif talk[-1]["role"] == "user":
        msg = {"role": "assistant", "tool_calls": [{"id": "g1", "type": "function", "function": {"name": "run_sql", "arguments": sql_in(talk[-1]["content"])}, "extra_content": {"google": {"thought_signature": "SIG"}}}]}
    else:
        call = talk[-2]["tool_calls"][0]
        if call.get("extra_content", {}).get("google", {}).get("thought_signature") != "SIG" or talk[-1]["tool_call_id"] != call["id"]:
            return refuse("Function call is missing a thought_signature")
        msg = {"role": "assistant", "content": number(talk[-1]["content"])}
    return 200, {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1000, "completion_tokens": 40, "total_tokens": 1100}}


# path: (who, answer, its error for a wrong key, its error for no credit)
WIRES = {"/v1/messages": ("anthropic", messages_api, (401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key KEY"}}),
                          (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the API."}})),
         "/deepseek/v1/messages": ("deepseek", messages_api, (401, {"error": {"message": "Authentication Fails, KEY is invalid", "type": "authentication_error"}}),
                                   (402, {"error": {"message": "Insufficient Balance", "type": "unknown_error"}})),
         "/v1/responses": ("openai", openai_api, (401, {"error": {"code": "invalid_api_key", "message": "Incorrect API key provided: KEY"}}),
                           (429, {"error": {"code": "credit_balance_exhausted", "type": "insufficient_quota", "message": "You have no prepaid funds left."}})),
         "/v1beta/openai/chat/completions": ("gemini", gemini_api, (400, [{"error": {"code": 400, "message": "Please pass a valid API key", "status": "INVALID_ARGUMENT"}}]),
                                             (402, [{"error": {"code": 402, "message": "Your Prepay credit balance is depleted."}}]))}


class Provider(BaseHTTPRequestHandler):
    """All four providers on one port, each with its own path and its own way to say no. The key decides what happens."""
    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        key = (self.headers.get("Authorization") or "").removeprefix("Bearer ") or self.headers.get("x-api-key")
        self.server.seen.append((key, self.path, ask["model"]))
        _, answer, bad, poor = WIRES[self.path]
        code, out = poor if key == POOR else bad if key != GOOD else self.server.instead or answer(ask)
        data = json.dumps(out).replace("KEY", key).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def addresses(s):
    return {k: f"http://127.0.0.1:{s.server_address[1]}{'/deepseek' if k == 'deepseek' else ''}" for k in llm.URLS}


def start():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    s.seen, s.instead = [], None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


@pytest.fixture
def provider(fresh, monkeypatch):
    """A first start with data but no AI, and both providers pointing at the pretend one."""
    s = start()
    (fresh / "none.yaml").write_text("data_dir: worlds/holdout-101\nskip_database: true\n")
    for k, url in addresses(s).items():
        monkeypatch.setitem(llm.URLS, k, url)
    for k in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        monkeypatch.setenv(k, "http://127.0.0.1:9")  # a typed key must not follow this
    yield s
    s.shutdown()


def everything(capsys=None):
    """All places a key could leak to."""
    files = [p for p in brain.glob.glob(os.path.join(brain.HOME, "**", "*"), recursive=True) if os.path.isfile(p)]
    b = brain.Brain()
    out = capsys.readouterr() if capsys else ("", "")
    return "".join(open(p).read() for p in files) + page.connections(b) + page.ai_state(b.cfg) + json.dumps(agent.overview(b), default=str) + out[0] + out[1]


@pytest.mark.parametrize("ai", agent.APIS)
def test_a_typed_key_is_tested_then_saved_and_can_be_removed(provider, ai, capsys):
    app.connect_ai({"ai": ai, "key": f" {GOOD} "})
    assert sources.security.items == {sources.TOKENS[ai]: GOOD} and {k for k, _, _ in provider.seen} == {GOOD}
    b = brain.Brain()
    assert b.ready and agent.status(b.cfg)["connected"] and "Remove the" in page.connections(b)
    assert {p for _, p, _ in provider.seen} == {p for p, w in WIRES.items() if w[0] == ai}  # and nobody else saw it
    assert [e["type"] for e in agent.chat(b, [{"role": "user", "text": "how many tests?"}])] == ["step", "text", "done"]  # the saved key answers
    assert agent.spent(b, ai)[0] > 0 and "SECRET" not in everything(capsys)
    ranked = brain.Brain(live=True)
    assert ranked.judge == llm.MODELS[ai] and not ranked.errors and agent.spent(ranked, ai)[1] > 0
    app.disconnect_ai({"ai": ai})
    assert not sources.security.items and not brain.Brain().ready and "Not connected" in page.ai_state(brain.load_config())


@pytest.mark.parametrize("ai", agent.APIS)
def test_a_failed_key_says_why_is_not_saved_and_costs_no_working_ai(provider, ai, monkeypatch, capsys):
    other = "deepseek" if ai != "deepseek" else "openai"
    app.connect_ai({"ai": other, "key": GOOD})
    name = llm.NAMES[ai]
    for key, why in ((BAD, rf"Not connected\. {name} refused this key \(40[01]\)"), (POOR, f"This {name} account has no credit to use"), ("has a space", "does not look like a key"), (GOOD, f"{name} could not be reached")):
        if key == GOOD:  # last: the network is gone
            monkeypatch.setitem(llm.URLS, ai, "http://127.0.0.1:9")
        with pytest.raises(ValueError, match=why) as e:
            app.connect_ai({"ai": ai, "key": key})
        assert key not in str(e.value) and "SECRET" not in everything(capsys)
        assert list(sources.security.items) == [sources.TOKENS[other]] and agent.status(brain.load_config())["ai"] == other and brain.Brain().ready


def test_odd_answers_get_a_plain_reason(provider):
    b = brain.Brain()
    cut = {"openai": {"status": "incomplete", "output": [], "usage": {"input_tokens": 9, "output_tokens": 8000}},
           "gemini": {"choices": [{"message": {"role": "assistant"}, "finish_reason": "length"}], "usage": {"prompt_tokens": 9, "completion_tokens": 0, "total_tokens": 8009}}}
    for ai, body in cut.items():
        for instead, why in (((200, body), "too long and was cut off"), ((200, {"hello": 1}), "cannot read"), ((503, {"error": {"message": "busy"}}), "has a problem right now"),
                             ((429, {"error": {"message": "You exceeded your current quota, please check your plan and billing details."}}), "reached a limit")):
            provider.instead = instead
            with pytest.raises(ValueError, match=why):
                agent.connect(b, ai, GOOD)
        assert agent.spent(b, ai)[0] == pytest.approx(llm.cost(llm.MODELS[ai], [9, 8000]))  # thinking that led nowhere is billed too
    assert not sources.security.items


def test_a_cut_off_ranking_is_not_kept_but_its_cost_is(provider):
    app.connect_ai({"ai": "openai", "key": GOOD})
    provider.instead = (200, {"status": "incomplete", "output": [], "usage": {"input_tokens": 9, "output_tokens": 16000}})
    b = brain.Brain(live=True)
    assert b.judge == "rules" and "no complete answer" in " ".join(b.errors) and agent.spent(b, "openai")[1] > 0.15
    provider.instead = None
    assert brain.Brain(live=True).judge == llm.MODELS["openai"]


def test_a_redirect_never_carries_the_key_away(provider, monkeypatch):
    class Away(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", f"{addresses(provider)['openai']}/v1/responses")
            self.end_headers()
        log_message = Provider.log_message
    s = ThreadingHTTPServer(("127.0.0.1", 0), Away)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for ai in ("openai", "gemini"):
        monkeypatch.setitem(llm.URLS, ai, f"http://127.0.0.1:{s.server_address[1]}")
        with pytest.raises(ValueError, match=r"\(302\)"):
            agent.connect(brain.Brain(), ai, GOOD)
    s.shutdown()
    assert not provider.seen


def test_models_can_be_changed_in_one_place(provider):
    cfg = brain.load_config()
    assert agent.pick(cfg | {"ai": "openai"}) == ("openai", "gpt-6.2-sol") and agent.pick(cfg | {"ai": "openai", "models": {"openai": "gpt-6-luna"}})[1] == "gpt-6-luna"
    assert agent.pick(cfg | {"ai": "anthropic", "model": "claude-opus-5-5"})[1] == "claude-opus-5-5"  # the older setting
    assert set(llm.MODELS) == set(llm.URLS) == set(llm.NAMES) and all(m in llm.PRICES for m in llm.MODELS.values())


def test_no_key_names_the_fix_and_a_key_in_the_environment_is_not_shadowed(provider, monkeypatch):
    with pytest.raises(ValueError, match="No key found. Paste it"):
        agent.connect(brain.Brain(), "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", GOOD)
    with pytest.raises(ValueError, match="already gets a key from ANTHROPIC_API_KEY"):
        agent.connect(brain.Brain(), "anthropic", BAD)
    agent.connect(brain.Brain(), "anthropic")
    assert "key found" in page.connections(brain.Brain()) and not sources.security.items


def test_switching_keeps_the_other_key_until_it_is_removed(provider):
    for ai in agent.APIS:
        app.connect_ai({"ai": ai, "key": GOOD})
    assert len(sources.security.items) == len(agent.APIS)
    app.disconnect_ai({"ai": "anthropic"})  # not the one in use
    assert agent.status(brain.load_config())["connected"] and brain.Brain().ready


def test_the_page_names_providers_not_models_and_shows_the_cost_first(provider):
    b = brain.Brain()
    html, most = page.connections(b), max(sum(agent.costs(b, k)) for k in agent.APIS)
    assert 0 < most < 0.30 and f"Connecting costs up to about {page.usd(most)}" in html and "no new calls after $2.00 for the chat and $2.00 for ranking" in html
    assert html.count('type="radio" name="ai"') == 4 and html.count("data-copy") == 1 and "Give this line to your AI agent" in html and not provider.seen
    app.connect_ai({"ai": "gemini", "key": GOOD})
    html += page.connections(brain.Brain()) + "".join(str(e) for e in agent.chat(brain.Brain(), [{"role": "user", "text": "how many tests?"}]))
    assert not [m for m in (*llm.MODELS.values(), "Sonnet", "Helium", "Sol", "Flash") if m in html]


def test_claude_code_is_one_click_only_when_signed_in(provider, monkeypatch):
    monkeypatch.setattr(agent.shutil, "which", lambda n: "/bin/claude" if n == "claude" else None)
    for out, said in (('{"loggedIn": true, "email": "person@example.com"}', "No key, no API bill"), ('{"loggedIn": false}', "not signed in"), ("unknown command", "No key, no API bill")):
        monkeypatch.setattr(agent.subprocess, "run", lambda *a, **k: agent.subprocess.CompletedProcess(a, 0, out, ""))
        html = page.ai_step(brain.Brain())
        assert said in html and "person@" not in html


def test_your_own_agent_can_be_the_ai(provider, tmp_path, capsys):
    assert app.rank() == 0 and "BACKLOG" in capsys.readouterr().out
    b = brain.Brain()
    rows = [{"id": i, "related": ["E13"] if i == "I15" else [], "duplicate_of": "", "shipped": False, "lift_mid": 0.02, "why": "Less typing."} for i in b.asked]
    path = tmp_path / "answers.json"
    for bad, why in ((rows[1:], "no judgement for"), ([rows[0] | {"related": ["E99"]}] + rows[1:], "not a past test: E99"), ({"a": 1}, "Send a list")):
        path.write_text(json.dumps(bad))
        assert app.rank(path) == 1 and why in capsys.readouterr().out and not brain.Brain().ready
    ask = {"method": "tools/call", "params": {"name": "rank_ideas", "arguments": {"judgements": rows}}}
    assert not mcp_server.handle(ask)["isError"]
    b = brain.Brain()
    assert b.ready and b.judge == "own-agent" and b.brief("I15")["cited"] == ["E13"] and not b.errors and not provider.seen
    assert "own chat" in page.ai_state(b.cfg) and "own chat" in list(agent.chat(b, [{"role": "user", "text": "hi"}]))[0]["text"] and app.check() == 0
    (brain.os.path.exists(brain.home("files")) or os.makedirs(brain.home("files")))
    open(brain.home("files", "more.csv"), "w").write("id,title,surface,segment\nX1,Bigger buttons,cart,all\n")
    assert "Ask it to rank them again" in " ".join(brain.Brain().errors)
    app.disconnect_ai({"ai": "own-agent"})
    app.connect_ai({"ai": "anthropic", "key": GOOD})
    assert "already ranks" in mcp_server.handle(ask)["content"][0]["text"]
