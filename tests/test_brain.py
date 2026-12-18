import io
import json
import os
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import duckdb
import pandas as pd
import pytest

import agent
import brain
import mcp_server
import sources


# ---------- SQL ----------

@pytest.mark.parametrize("sql", ["drop table ideas", "insert into ideas select * from ideas", "select 1; select 2", "copy ideas to 'x.csv'", "attach 'x.db'", "select * from '/etc/hosts'",
                                 "select * from read_csv('/etc/hosts')", "select * from sniff_csv('/etc/hosts')", "select getenv('HOME')", "set enable_external_access=true", "pragma database_list", "not sql",
                                 "select path from duckdb_databases()", "select \"read_csv\" ('/etc/hosts')"])
def test_sql_that_writes_or_leaves_the_tables_is_refused(sql):
    db = brain.Database({"ideas": pd.DataFrame({"a": [1]})})
    with pytest.raises(ValueError):
        db.query(sql)
    assert db.query("select a from ideas")["rows"] == [[1]]


def test_sql_is_capped_in_rows_and_time(monkeypatch):
    db = brain.Database({})
    r = db.query("select * from range(1000)")
    assert len(r["rows"]) == brain.MAX_SQL_ROWS and r["more_rows"]
    monkeypatch.setattr(brain, "SQL_SECONDS", 0.2)
    with pytest.raises(ValueError, match="stopped"):
        db.query("select sum(a.range * b.range) from range(1000000) a, range(1000000) b")


def test_your_database_is_attached_read_only(tmp_path):
    p = str(tmp_path / "shop.duckdb")
    c = duckdb.connect(p)
    c.execute("create table orders as select 7 as n")
    c.close()
    db = brain.Database({}, p)
    assert db.query("select n from db.main.orders")["rows"] == [[7]] and db.schema[0][0] == "db.main.orders"
    for bad in (str(tmp_path / "none"), "postgresql://u:secret@h/db", "postgresql://u@h/db?password=secret"):
        with pytest.raises(ValueError):
            brain.Database({}, bad)


def test_own_tables_are_shaped_by_queries_and_never_mix_with_the_demo(home, tmp_path):
    folder = tmp_path / "db"
    folder.mkdir()
    (folder / "ab.csv").write_text("k,n,p,d1,d2,uc,uv,oc,ov\nT1,Bigger button,cart,2026-01-01,2026-01-15,1000,1000,100,120\nT2,No users,cart,2026-01-01,2026-01-15,0,10,0,1\n")
    (home / "none.yaml").write_text(f"""sources:
  database:
    target: {folder}
    queries:
      experiments: select k as id, n as title, p as surface, 'all' as segment, d1 as start, d2 as "end", uc as users_control, uv as users_variant, oc as orders_control, ov as orders_variant, 'won' as verdict from ab
      ideas: select 'J1' as id, 'Even bigger button' as title, 'cart' as surface, 'all' as segment
""")
    b = brain.Brain()
    assert not b.demo and list(b.w["experiments"].id) == ["T1"] and [x["id"] for x in b.briefs] == ["J1"] and "left out" in b.errors[0]
    r = b.w["reach"].iloc[0]  # no reach table: the test's own traffic, 2,000 users over 2 weeks
    assert r.weekly_sessions == 1000 and r.conversion == 0.1
    assert b.goal() is None


# ---------- connectors, against a pretend server that answers like the documented APIs ----------

GB_TESTS = [{"id": "exp_1", "name": "Green button", "status": "stopped", "hypothesis": "Green stands out", "tags": ["page:cart"], "settings": {"goals": [{"metricId": "m1"}]},
             "variations": [{"variationId": "0", "name": "Control"}, {"variationId": "1", "name": "Green"}], "phases": [{"dateStarted": "2026-01-01T00:00:00Z", "dateEnded": "2026-01-15T00:00:00Z"}]},
            {"id": "exp_2", "name": "Revenue test", "status": "stopped", "tags": [], "settings": {"goals": [{"metricId": "m2"}]}, "variations": [], "phases": []}]


def gb_result(i, m, a, b):
    v = lambda k, u, n: {"variationId": k, "users": u, "analyses": [{"engine": "bayesian", "numerator": n, "denominator": u}]}
    return {"experimentId": i, "results": [{"dimension": "", "metrics": [{"metricId": m, "variations": [v("0", *a), v("1", *b)]}]}]}


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        u, q = urlparse(self.path), parse_qs(urlparse(self.path).query)
        if not (self.headers.get("Authorization") or "").startswith(("Bearer good", "Basic ")):
            return self.out({}, 401)
        if u.path == "/away/api/v1/experiments":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/steal")
            return self.end_headers()
        second = q.get("offset") == ["1"]
        self.out({"/api/v1/experiments": {"experiments": [GB_TESTS[second]], "hasMore": not second, "nextOffset": 1},
                  "/api/v1/experiments/results": {"experimentResults": [gb_result("exp_1", "m1", (1000, 100), (1000, 150)), gb_result("exp_2", "m2", (10, 999), (10, 1200))], "hasMore": False},
                  "/rest/api/3/search/jql": {"issues": [{"key": "AB-2", "fields": {"summary": "Trust badges", "labels": [], "description": None}}]} if "nextPageToken" in q else
                  {"nextPageToken": "t", "issues": [{"key": "AB-1", "fields": {"summary": "Red button", "labels": ["page:cart"], "description": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "From a customer call"}]}]}}}]},
                  "/api/1.0/projects/77/tasks": {"data": [{"gid": "2", "name": "Gift wrap", "notes": "", "tags": []}, {"gid": "3", "name": ""}], "next_page": None} if "offset" in q else
                  {"next_page": {"offset": "o"}, "data": [{"gid": "1", "name": "Shorter form", "notes": "Asked by support", "tags": [{"name": "page:cart"}, {"name": "audience:email"}]}]},
                  "/wiki/api/v2/spaces": {"results": [{"id": "9"}] if q.get("keys") == ["GROW"] else []},
                  "/wiki/api/v2/spaces/9/pages": {"results": [{"id": "1", "title": "Rules", "body": {"storage": {"value": "<h1>Rules</h1><p>No pop-ups &amp; no timers</p>"}}}], "_links": {"next": "/wiki/api/v2/spaces/9/more"}},
                  "/wiki/api/v2/spaces/9/more": {"results": [{"id": "2", "title": "Empty", "body": {}}], "_links": {}}}.get(u.path, {}))

    def out(self, obj, code=200):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def fake(monkeypatch):
    s = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("GROWTHBOOK_API_KEY", "good")
    monkeypatch.setenv("ATLASSIAN_API_TOKEN", "good")
    monkeypatch.setattr(sources, "save_token", lambda *a: pytest.fail("a test must not touch the Keychain"))
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def test_connectors_read_every_page_and_join_into_one_ranked_list(fake):
    at = {"url": fake, "email": "a@example.com"}
    brain.save_settings({"sources": {"growthbook": {"url": fake}, "jira": at | {"jql": "x"}, "confluence": at | {"space": "GROW"}}})
    gb = brain.sync("growthbook")
    assert [(e["id"], e["surface"], e["orders_variant"], e["verdict"], e["end"]) for e in gb["experiments"]] == [("exp_1", "cart", 150, "won", "2026-01-15")] and gb["note"].startswith("1 skipped")
    assert [i["id"] for i in brain.sync("jira")["ideas"]] == ["AB-1", "AB-2"]
    assert "No pop-ups & no timers" in brain.sync("confluence")["docs"][0]["text"]
    b = brain.Brain()
    assert not b.demo and [x["id"] for x in b.briefs] == ["AB-1"] and [u["id"] for u in b.unplaced] == ["AB-2"]
    assert b.search("customer call")[0]["source"] == "Jira"


def test_connector_problems_are_plain_and_a_redirect_never_gets_the_token(fake, monkeypatch):
    with pytest.raises(ValueError, match="302"):
        sources.growthbook({"url": fake + "/away"})
    with pytest.raises(ValueError, match="https"):
        sources.growthbook({"url": "http://example.com"})
    with pytest.raises(ValueError, match="NOPE"):
        sources.confluence({"url": fake, "email": "a", "space": "NOPE"})
    monkeypatch.setenv("GROWTHBOOK_API_KEY", "bad")
    with pytest.raises(ValueError, match="refused"):
        sources.growthbook({"url": fake})


def test_files():
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("word/document.xml", '<w:document xmlns:w="u"><w:body><w:p><w:r><w:t>Hello </w:t></w:r><w:r><w:t>there</w:t></w:r></w:p></w:body></w:document>')
    assert sources.read_file("a.docx", z.getvalue())[0]["text"] == "Hello there"
    docs, _, _, errors = sources.read_folder("demo/documents")
    assert not errors and any(d["title"] == "test-review-2026.pptx, slide 3" and "Low stock warning" in d["text"] for d in docs)


# ---------- new ideas and MCP ----------

def test_a_new_idea_gets_the_same_math_and_joins_the_list():
    b = brain.Brain()
    i09 = b.brief("I09")
    s = b.size("department", "all", i09["cited"])
    assert s["guess_extra_orders_week"] == pytest.approx(i09["estimate"]["extra_orders_week"])
    new = agent.call(b, "save_idea", {"title": "Returns line in the basket", "page": "cart", "audience": "all", "related_tests": ["E17"], "why": "w"})
    again = brain.Brain()
    assert again.brief(new["id"])["title"] == "Returns line in the basket" and len(again.briefs) == len(b.briefs) + 1
    for bad in ({"page": "moon"}, {"related_tests": ["E99"]}):
        with pytest.raises(ValueError):
            agent.call(b, "save_idea", {"title": "x", "page": "cart", "related_tests": [], "why": ""} | bad)


def test_mcp_over_stdio():
    lines = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
             {"id": 3, "method": "tools/call", "params": {"name": "run_sql", "arguments": {"sql": "select count(*) as n from past_tests"}}},
             {"id": 4, "method": "tools/call", "params": {"name": "run_sql", "arguments": {"sql": "drop table ideas"}}}, {"id": 5, "method": "nope"}]
    r = subprocess.run([sys.executable, os.path.abspath(mcp_server.__file__)], input="\n".join(json.dumps({"jsonrpc": "2.0"} | m) for m in lines), capture_output=True, text=True, timeout=60)
    out = {m["id"]: m for m in map(json.loads, r.stdout.splitlines())}
    assert out[1]["result"]["protocolVersion"] == "2025-06-18" and {t["name"] for t in out[2]["result"]["tools"]} == {t["name"] for t in agent.TOOLS}
    assert not out[3]["result"]["isError"] and out[4]["result"]["isError"] and "error" in out[5] and len(out) == 5


# ---------- found by trying to break it ----------

def put(name, text):
    os.makedirs(brain.home("files"), exist_ok=True)
    open(brain.home("files", name), "w").write(text)


def test_bad_rows_are_left_out_and_named():
    good = open("worlds/holdout-101/experiments.csv").read()
    put("tests.csv", good + "B1,Bad date,cart,all,garbage,2026-01-02,10,10,1,1,won\nB2,No orders,cart,all,2026-01-01,2026-01-20,10,10,1,,won\n"
        "B3,Too many,cart,all,2026-01-01,2026-01-20,10,10,1,99,won\nE03,Twice,cart,all,2026-01-01,2026-01-20,10,10,1,1,won\n")
    put("ideas.csv", open("worlds/holdout-101/ideas.csv").read() + "I30,Brand new,nopage,all\nI31,,nopage,all\n")
    put("reach.csv", open("data/reach.csv").read() + "dead,all,0,0\nflat,all,100,0\n")
    b = brain.Brain()
    text = " ".join(b.errors)
    assert len(b.w["experiments"]) == 22 and all(x in text for x in ("B1, B2, B3", "E03", "2 pages")) and not b.demo
    json.dumps([x["estimate"] for x in b.briefs], allow_nan=False)
    assert [u["id"] for u in b.unplaced] == ["I30", "I31"]


def test_the_app_stays_up_when_the_data_is_hopeless():
    import app
    import page
    put("experiments.csv", "id,title,surface,segment,start,end,users_control,users_variant,orders_control,orders_variant,verdict\nX,x,cart,all,garbage,g,1,1,1,1,won\n")
    assert "left out" in page.home(app.current())
    with open(os.path.join(brain.HOME, "settings.json"), "w") as f:
        f.write("{bad")
    assert "experiments.csv" in page.connections(app.current()) and os.path.exists(brain.home("settings.json.broken"))
    with open(brain.LOCAL, "w") as f:
        f.write("a: [1\n")
    assert "proposer.local.yaml" in page.home(app.current())


def test_own_documents_end_the_demo_and_decisions_stay_apart():
    import app
    app.decide({"id": "I09", "status": "approved"})
    put("plan.md", "# Plan\nGrow abroad")
    b = app.current()
    assert not b.demo and not b.decisions() and {d["source"] for d in b.docs} == {"File"} and len(b.docs) == 1


def test_an_idea_without_related_tests_is_not_called_a_loser():
    import page
    b = brain.Brain()
    new = b.add_idea("Something unheard of", "cart", "all", [], "why")
    b = brain.Brain()
    html = page.detail(b, b.brief(new["id"]))
    assert b.brief(new["id"])["group"] == "unknown" and "similar tests lost" not in html


def test_a_login_never_reaches_a_page_or_the_prompt(home):
    (home / "none.yaml").write_text("data_dir: ''\nsources:\n  database: {target: 'postgresql://reader@127.0.0.1:1/shop?password=SENTPW'}\n")
    import page
    b = brain.Brain()
    assert b.errors and "SENTPW" not in json.dumps(agent.overview(b), default=str) + page.home(b) + page.connections(b) + agent.system_prompt(b)


def test_confluence_cannot_send_the_token_elsewhere(monkeypatch):
    seen = []
    monkeypatch.setenv("ATLASSIAN_API_TOKEN", "good")
    monkeypatch.setattr(sources, "get", lambda url, head: seen.append(url) or ({"results": [{"id": "9"}]} if "keys=" in url else {"results": [], "_links": {"next": ".evil.example/wiki/x"}}))
    with pytest.raises(ValueError, match="outside"):
        sources.confluence({"url": "https://team.atlassian.net", "email": "a", "space": "G"})
    assert not any("evil" in u for u in seen)


def test_a_page_load_never_waits_for_the_ai_and_a_late_file_is_read(monkeypatch):
    import threading
    import app
    import llm
    asked, go = threading.Event(), threading.Event()

    def slow(p, provider, model):
        asked.set()
        assert go.wait(10)
        return "[]", [0, 0]
    monkeypatch.setattr(llm, "fetch", slow)
    monkeypatch.setattr(agent, "pick", lambda cfg: ("claude-code", "claude-code"))
    for n in ("experiments", "ideas"):
        put(f"{n}.csv", open(f"worlds/holdout-101/{n}.csv").read())
    app.current()
    back = threading.Thread(target=app.run, daemon=True)
    back.start()
    assert asked.wait(10)
    put("late.csv", "id,title,surface,segment\nL1,Came in late,cart,all\n")
    page_load = threading.Thread(target=app.current, daemon=True)
    page_load.start()
    page_load.join(5)
    waited = page_load.is_alive()
    go.set()
    back.join(10)
    assert not waited and app.NOW["brain"].judge == "claude-code" and app.NOW["brain"].brief("L1")


def test_asana_with_a_token_typed_on_the_page(fake, monkeypatch):
    import app
    import page
    kept = []
    monkeypatch.setattr(sources, "save_token", lambda *a: kept.append(a))
    monkeypatch.delenv("ASANA_ACCESS_TOKEN", raising=False)
    form = {"url": fake, "project": "https://app.asana.com/1/5/project/77/list/9"}
    with pytest.raises(ValueError, match="refused"):
        app.connect({"source": "asana", "settings": form | {"token": "wrong"}})
    assert not kept and "asana" not in brain.load_config()["sources"]
    app.connect({"source": "asana", "settings": form | {"token": "good-SECRET"}})
    assert kept == [("asana", "good-SECRET")]
    got = brain.read_json(brain.home("sources", "asana.json"), {})
    assert [(i["id"], i["surface"], i["segment"]) for i in got["ideas"]] == [("A1", "cart", "email"), ("A2", "", "all")] and got["docs"][0]["text"] == "Asked by support"
    on_disk = "".join(open(p).read() for p in brain.glob.glob(os.path.join(brain.HOME, "**", "*.json"), recursive=True))
    b = brain.Brain()
    assert "SECRET" not in on_disk + page.connections(b) + json.dumps(agent.overview(b), default=str)


def test_a_token_cannot_smuggle_a_command_and_a_bad_project_link_is_named(monkeypatch):
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: pytest.fail("must not run"))
    for bad in ('abcdefgh"\ndelete-keychain x', "has space in it", "short", "a" * 9 + "\n"):
        with pytest.raises(ValueError, match="token"):
            sources.save_token("asana", bad)
    with pytest.raises(ValueError, match="one project"):
        sources.asana({"project": "https://app.asana.com/home", "token": "x"})
