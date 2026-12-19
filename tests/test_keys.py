"""The "Your AI" step against a pretend provider: a real HTTP server, the real Anthropic SDK, no money."""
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


class Provider(BaseHTTPRequestHandler):
    """Speaks the Messages API. The key decides what happens."""
    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        key = (self.headers.get("Authorization") or "").removeprefix("Bearer ") or self.headers.get("x-api-key")
        self.server.seen.append((key, self.path, ask["model"]))
        if key == POOR:
            code, out = self.server.no_credit
        elif key != GOOD:
            code, out = 401, {"type": "error", "error": {"type": "authentication_error", "message": f"invalid key {key}"}}
        else:
            last, system = ask["messages"][-1]["content"], "system" in ask
            if not system:
                content = [{"type": "text", "text": "[]"}]
            elif isinstance(last, str):
                sql = re.search(r"once with: (.*?)\. Then", last)
                content = [{"type": "tool_use", "id": "t1", "name": "run_sql", "input": {"sql": sql[1] if sql else "SELECT count(*) AS n FROM past_tests"}}]
            else:
                content = [{"type": "text", "text": str(json.loads(last[0]["content"])["rows"][0][0])}]
            code, out = 200, {"id": "m1", "type": "message", "role": "assistant", "model": ask["model"], "content": content,
                              "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 100}}
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def start():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    s.seen, s.no_credit = [], (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the API."}})
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


@pytest.fixture
def provider(fresh, monkeypatch):
    """A first start with data but no AI, and both providers pointing at the pretend one."""
    s = start()
    (fresh / "none.yaml").write_text("data_dir: worlds/holdout-101\nskip_database: true\n")
    for k in llm.URLS:
        monkeypatch.setitem(llm.URLS, k, f"http://127.0.0.1:{s.server_address[1]}")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")  # a typed key must not follow this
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
    assert [e["type"] for e in agent.chat(b, [{"role": "user", "text": "how many tests?"}])] == ["step", "text", "done"]  # the saved key answers
    assert agent.spent(b, ai)[0] > 0 and "SECRET" not in everything(capsys)
    app.disconnect_ai({"ai": ai})
    assert not sources.security.items and not brain.Brain().ready and "Not connected" in page.ai_state(brain.load_config())


@pytest.mark.parametrize("key,why", [(BAD, r"Anthropic refused this key \(401\)"), (POOR, "no credit to use.*balance is too low"), ("has a space", "does not look like a key")])
def test_a_failed_key_says_why_is_not_saved_and_costs_no_working_ai(provider, key, why, capsys):
    app.connect_ai({"ai": "deepseek", "key": GOOD})
    with pytest.raises(ValueError, match=why) as e:
        app.connect_ai({"ai": "anthropic", "key": key})
    assert key not in str(e.value) and key not in everything(capsys)
    assert sources.security.items == {"DEEPSEEK_API_KEY": GOOD} and agent.status(brain.load_config())["ai"] == "deepseek" and brain.Brain().ready


def test_deepseek_answers_402_and_no_network_is_named(provider, monkeypatch):
    provider.no_credit = (402, {"error": {"message": "Insufficient Balance", "type": "unknown_error"}})
    with pytest.raises(ValueError, match="no credit to use.*Insufficient Balance"):
        agent.connect(brain.Brain(), "deepseek", POOR)
    monkeypatch.setitem(llm.URLS, "anthropic", "http://127.0.0.1:9")
    with pytest.raises(ValueError, match="could not be reached"):
        agent.connect(brain.Brain(), "anthropic", GOOD)
    assert not sources.security.items


def test_no_key_names_the_fix_and_a_key_in_the_environment_is_not_shadowed(provider, monkeypatch):
    with pytest.raises(ValueError, match="No key found. Paste it"):
        agent.connect(brain.Brain(), "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", GOOD)
    with pytest.raises(ValueError, match="already gets a key from ANTHROPIC_API_KEY"):
        agent.connect(brain.Brain(), "anthropic", BAD)
    agent.connect(brain.Brain(), "anthropic")
    assert "Uses the key from ANTHROPIC_API_KEY" in page.connections(brain.Brain()) and not sources.security.items


def test_switching_keeps_the_other_key_until_it_is_removed(provider):
    for ai in agent.APIS:
        app.connect_ai({"ai": ai, "key": GOOD})
    assert len(sources.security.items) == 2
    app.disconnect_ai({"ai": "anthropic"})  # not the one in use
    assert agent.status(brain.load_config())["connected"] and brain.Brain().ready


def test_the_page_shows_cost_and_cap_before_the_test(provider):
    html = page.connections(brain.Brain())
    test, rank = agent.costs(brain.Brain(), "anthropic")
    assert 0 < test < 0.10 and 0 < rank < 0.20 and f"The test costs about {page.usd(test)}" in html
    assert "no new calls after $2.00 for the chat and $2.00 for ranking" in html and 'type="password" name="key"' in html and not provider.seen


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
