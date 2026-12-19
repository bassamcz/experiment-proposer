"""Experiment Proposer app: ranked experiments, one page per experiment, and a chat that knows all of it.

  .venv/bin/python app.py            then open http://127.0.0.1:8766
  PORT=9000 .venv/bin/python app.py

  .venv/bin/python app.py check      is everything connected? Asks your AI one real question
  .venv/bin/python app.py advise "free returns note in the cart"     did we run this before, and what speaks for or against it?
  .venv/bin/python app.py propose cart                               one new experiment, for a page, a goal or nothing at all
  .venv/bin/python app.py rank       your own AI agent links the ideas to past tests: prints the task, `rank answers.json` saves the answer

The app asks for three things first: past experiments, a database, an AI. Your AI agent can do that with INSTALL-WITH-AI.md.
Plain JSON for scripts (an AI agent should use mcp_server.py instead):
  GET  /api/briefs     ranked briefs with evidence, estimate, decision and a ready prompt
  POST /api/decide     {"id": "I12", "status": "approved" | "rejected" | "waiting"}
  POST /api/run        re-rank now (the app also re-ranks every run_every_days)
Nothing runs an experiment. Approving only records the decision.
"""
import base64
import datetime as dt
import json
import os
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import agent
import brain
import page
import sources

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = threading.Lock()
NOW = {"brain": None, "stamp": None, "ts": 0, "busy": False}
MAX_BODY = 40_000_000
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src data: https://fonts.gstatic.com; "
       "img-src 'self' data:; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")


def now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def current():
    """The brain, reloaded when a setting, file or saved idea changed (also when an outside agent changed it)."""
    with LOCK:
        s = brain.stamp()
        if NOW["stamp"] != s:
            try:
                fresh = brain.Brain()
            except Exception as e:  # keep the app and the Connections page alive, so the bad source can be removed there
                traceback.print_exc()
                fresh = brain.Brain(bare=True)
                fresh.errors.append(f"Your data could not be read, so nothing is shown: {str(e)[:300]}")
            NOW.update(brain=fresh, stamp=s)
            if NOW["brain"].unread:  # an idea came in through the chat or an outside agent: check it against the documents
                run_soon()
        return NOW["brain"]


def inputs():
    """The stamp without the files a background read writes itself."""
    return [x for x in brain.stamp() if not x[0].endswith(("llm_cache.json", "reviews.json"))]


def run():
    """Read the connectors again and let the AI judge what is new. Slow, so it runs beside the page."""
    if NOW["busy"]:
        return
    NOW["busy"] = True
    try:
        problems = []
        for n in brain.load_config()["sources"]:
            if n in sources.CONNECTORS:
                try:
                    brain.sync(n)
                except ValueError as e:
                    problems.append(f"{n}: {e}. Showing the last copy.")
        while True:
            seen = inputs()
            fresh = brain.Brain(live=True)
            fresh.errors += problems
            with LOCK:
                if inputs() == seen:
                    NOW.update(brain=fresh, stamp=brain.stamp(), ts=time.time())
                    break  # otherwise a file or idea came in meanwhile: read again with it
    except Exception:  # a broken source must not stop the app; the last good brain stays
        traceback.print_exc()
        NOW["ts"] = time.time()
    finally:
        NOW["busy"] = False


def run_soon():
    threading.Thread(target=run, daemon=True).start()


def scheduler():
    while True:
        time.sleep(60)
        try:
            if time.time() - NOW["ts"] >= brain.load_config().get("run_every_days", 7) * 86400:
                run()
        except Exception:  # try again in a minute
            traceback.print_exc()


def briefs_json():
    b = current()
    d, g = b.decisions(), b.goal()
    return [] if not b.ready else [x | {"decision": d.get(x["id"], {"status": "waiting"}), "goal": b.share(x), "documents_say": b.review.get(x["id"]), "prompt": page.ai_prompt(x, goal=g)} for x in b.briefs]


# ---------- what the page can change ----------

def decide(a):
    b = current()
    if not b.brief(a.get("id")) or a.get("status") not in ("approved", "rejected", "waiting"):
        raise ValueError("unknown id or status")
    with brain.LOCK:
        d = b.decisions()
        d.pop(a["id"], None)
        if a["status"] != "waiting":
            d[a["id"]] = {"status": a["status"], "at": now()}
        brain.write_json(brain.home("decisions.json"), d)


def goal(a):
    try:
        g = {"metric": " ".join(str(a["metric"]).split())[:60], "by": dt.date.fromisoformat(str(a["by"])).isoformat(), "note": str(a.get("note") or "").strip()[:600]}
        g |= {k: float(a[k]) for k in ("now", "target", "per_order")}
    except (KeyError, ValueError, TypeError):
        raise ValueError("Fill in every field except the last one.") from None
    if not g["metric"] or not all(0 <= g[k] < 1e15 for k in ("now", "target", "per_order")):
        raise ValueError("Use numbers of zero or more.")
    if g["target"] <= g["now"]:
        raise ValueError("The goal must be higher than today.")
    brain.write_json(brain.home("goal.json"), g)
    run_soon()


def connect(a):
    n, cfg = a.get("source"), {k: str(v).strip() for k, v in (a.get("settings") or {}).items() if str(v).strip()}
    typed = cfg.pop("token", "")  # goes to the Keychain or nowhere, never into settings.json
    if n == "database":
        if not cfg.get("target"):
            raise ValueError("Type the address of the database.")
        try:
            if not brain.Database({}, cfg["target"]).schema:
                raise ValueError("it opened, but there are no tables in it")
        except ValueError as e:
            raise ValueError(f"Not connected: {e}") from None
        except Exception:
            raise ValueError("Not connected: this address does not work.") from None
        brain.save_settings({"sources": {"database": {**brain.load_config()["sources"].get("database", {}), **cfg}}})
    elif n in sources.CONNECTORS:
        missing = [label for f, label, default, _ in page.FORMS[n][2] if not cfg.get(f) and f != "metric"]
        if missing:
            raise ValueError("Fill in: " + ", ".join(missing))
        try:
            brain.sync(n, cfg | ({"token": typed} if typed else {}))  # read first, save after: a failed try never costs you a working connection
            if typed:
                sources.save_token(n, typed)
        except ValueError as e:
            raise ValueError(f"Not connected: {e}") from None
        brain.save_settings({"sources": {n: cfg}})
    else:
        raise ValueError("unknown source")
    run_soon()


def drop(n):
    with brain.LOCK:
        s = brain.read_json(brain.home("settings.json"), {})
        s.get("sources", {}).pop(n, None)
        brain.write_json(brain.home("settings.json"), s)
        if os.path.exists(brain.home("sources", f"{n}.json")):
            os.remove(brain.home("sources", f"{n}.json"))


def disconnect(a):
    if a.get("source") not in ("database", *sources.CONNECTORS):
        raise ValueError("unknown source")
    drop(a["source"])
    if a["source"] == "database":
        brain.save_settings({"skip_database": True})  # leaving it out later must not send anyone back to the setup


def skip_database(a):
    brain.save_settings({"skip_database": True})
    run_soon()


def upload(a):
    name = os.path.basename(str(a.get("name", "")).replace("\\", "/"))
    if name.startswith(".") or os.path.splitext(name)[1].lower() not in (*sources.DOC_TYPES, ".csv"):
        raise ValueError(f"{name or 'This file'}: use pptx, docx, pdf, md, txt or csv.")
    data = base64.b64decode(a.get("data", ""))
    if name.lower().endswith(".csv"):
        try:
            if not len(brain.pd.read_csv(sources.io.BytesIO(data)).columns) > 1:
                raise ValueError
        except Exception:
            raise ValueError(f"{name} is not a table with columns separated by commas.") from None
    else:
        try:
            found = sources.read_file(name, data)
        except Exception:
            raise ValueError(f"{name} could not be read. Is it damaged or locked?") from None
        if not found:
            raise ValueError(f"{name} has no text to read. Scanned pages are pictures, not text.")
    os.makedirs(brain.home("files"), exist_ok=True)
    with open(brain.home("files", name), "wb") as f:
        f.write(data)
    run_soon()


def remove(a):
    path = brain.home("files", os.path.basename(str(a.get("name", ""))))
    if not os.path.isfile(path):
        raise ValueError("no such file")
    os.remove(path)


def connect_ai(a):
    if a.get("ai") not in agent.AIS:
        raise ValueError("Pick one first.")
    agent.connect(current(), a["ai"], str(a.get("key") or "").strip() or None)
    run_soon()


def disconnect_ai(a):
    if a.get("ai") not in agent.AIS:
        raise ValueError("unknown AI")
    agent.disconnect(a["ai"])


def add(a):
    """The button under a proposal. The only way a proposed experiment gets on the list from there."""
    try:
        return {"id": current().add_idea(a["title"], a["page"], a.get("audience") or "all", [str(t) for t in a.get("tests") or []], a.get("why", ""))["id"]}
    except KeyError as e:
        raise ValueError(f"missing {e}") from None


def rerun(a):
    run()
    return {"message": "; ".join(current().errors) or "ranked"}


POSTS = {"/api/decide": decide, "/api/goal": goal, "/api/connect": connect, "/api/disconnect": disconnect, "/api/upload": upload, "/api/remove": remove, "/api/ai": connect_ai, "/api/ai-off": disconnect_ai, "/api/skip-database": skip_database, "/api/run": rerun, "/api/add": add}


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, ctype="text/html; charset=utf-8", code=200):
        data = body.encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def json(self, obj, code=200):
        self.reply(json.dumps(obj, indent=1, default=str), "application/json", code)

    def refused(self, post=False):
        """Only this machine: a foreign Host (DNS rebinding) or a non-JSON POST (another site's form) is refused."""
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            self.reply("forbidden", "text/plain", 403)
            return True
        if post and (self.headers.get("Content-Type") or "").split(";")[0] != "application/json":
            self.reply("send application/json", "text/plain", 415)
            return True
        return False

    def do_GET(self):
        if self.refused():
            return
        path = self.path.split("?")[0]
        if path in ("/style.css", "/app.js"):
            names = ("bricolage.css", "board.css", "app.css") if path == "/style.css" else ("app.js",)
            text = "\n".join(open(os.path.join(HERE, "assets", n)).read() for n in names)
            return self.reply(text, "text/css; charset=utf-8" if path == "/style.css" else "text/javascript; charset=utf-8")
        if path == "/api/busy":
            return self.json({"busy": NOW["busy"]})
        if path == "/api/ai":
            return self.json({"html": page.ai_state(brain.load_config())})
        try:
            if path == "/api/briefs":
                return self.json(briefs_json())
            b = current()
            if path == "/" and not b.ready:
                self.send_response(302)
                self.send_header("Location", "/connections")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            if path == "/":
                return self.reply(page.home(b, NOW["busy"]))
            if path == "/connections":
                return self.reply(page.connections(b, NOW["busy"]))
            if b.ready and path.startswith("/experiment/") and b.brief(path.split("/", 2)[2]):
                return self.reply(page.detail(b, b.brief(path.split("/", 2)[2])))
            if path.startswith("/test/"):
                t = next((t for t in b.w["experiments"].itertuples() if t.id == urllib.parse.unquote(path[6:])), None)
                if t:
                    return self.reply(page.past(b, t))
        except Exception as e:
            traceback.print_exc()
            return self.reply(f"<p>The data could not be read: {page.esc(e)}. Fix the file, or the settings in .proposer/settings.json and proposer.local.yaml, then reload.</p>", code=500)
        return self.reply('<p>This page does not exist. <a href="/">See all experiments</a></p>', code=404)

    def do_POST(self):
        if self.refused(post=True):
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self.json({"error": "Too large: files up to 28 MB."}, 413)
        try:
            a = json.loads(self.rfile.read(n) or b"{}")
            assert isinstance(a, dict)
        except (ValueError, AssertionError):
            return self.json({"error": "send a JSON object"}, 400)
        if self.path == "/api/chat":
            return self.chat(a)
        if self.path not in POSTS:
            return self.json({"error": "not found"}, 404)
        try:
            return self.json({"ok": True} | (POSTS[self.path](a) or {}))
        except ValueError as e:
            return self.json({"error": str(e)}, 400)

    def chat(self, a):
        """One JSON event per line while the AI works."""
        # the sizing behind an earlier answer goes along, so "yes, add it" saves the idea with the numbers that were agreed to
        used = lambda m: f"\n\n[You sized this with size_idea {json.dumps(m['sized'])}. If they say yes, call save_idea with exactly these tests.]" if m["role"] == "assistant" and m.get("sized") else ""
        msgs = [{"role": m["role"], "text": str(m["text"])[:20000] + used(m)} for m in a.get("messages") or [] if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("text")][-20:]
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        if not msgs or msgs[-1]["role"] != "user":
            return self.json({"error": "ask something"}, 400)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        events = agent.chat(current(), msgs, a.get("about"), a["mode"] if a.get("mode") in agent.MODES else None)
        try:
            for e in events:
                self.wfile.write(json.dumps(e, default=str).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):  # the person left the page
            events.close()

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 64  # the default of 5 drops connections when a browser opens several at once
    daemon_threads = True


def check():
    """For an AI agent that sets this up: read every source, ask the AI a real question, rank once. Exit code 0 when all is ready."""
    for n in brain.load_config()["sources"]:
        if n in sources.CONNECTORS:
            try:
                brain.sync(n)
                print(f"ok       {n}: read")
            except ValueError as e:
                print(f"PROBLEM  {n}: {e}")
    b = brain.Brain()
    tests, skip = len(b.w["experiments"]), b.cfg.get("skip_database") and not b.cfg["sources"].get("database")
    print(f"{'ok      ' if tests else 'MISSING '} past tests: {tests}, ideas: {len(b.w['ideas'])}, document parts: {len(b.docs)}")
    print(f"{'ok      ' if b.db_ok or skip else 'MISSING '} database: {'connected' if b.db_ok else 'skipped' if skip else 'not connected. Connect one, or set skip_database: true'}")
    try:
        agent.connect(b, b.cfg.get("ai", "auto"))
        ai = True
        used = brain.load_config()["ai"]
        print(f"ok       AI: {agent.AIS[used]} {'sent in a ranking' if used == 'own-agent' else 'answered a test question from your data'}")
    except ValueError as e:
        ai = False
        print(f"MISSING  AI: {e}")
    if tests and (b.db_ok or skip) and ai:
        b = brain.Brain(live=True)
        print(f"ok       ranked {len(b.briefs)} ideas, related tests picked by {'simple rules' if b.judge == 'rules' else b.judge}")
    if b.unplaced:
        print(f"note     {len(b.unplaced)} set aside, no past tests or traffic numbers for that page and audience: {', '.join(str(u['id']) for u in b.unplaced[:20])}")
    for e in b.errors:
        print(f"PROBLEM  {e}")
    print("Ready. Start the app." if b.ready else "Not ready yet.")
    return 0 if b.ready and (b.db_ok or skip) and ai else 1


def rank(path=None):
    try:
        out = agent.rank_ideas(brain.Brain(), json.load(open(path)) if path else None)
    except (ValueError, OSError) as e:
        print(f"PROBLEM  {e}")
        return 1
    print(json.dumps(out, indent=1, default=str) if path else out["task"])
    return 0


def consult(mode, words):
    """Advise or Propose in the terminal. Asks before it adds anything."""
    b, card = brain.Brain(), None
    if not b.ready:
        print("The setup is not finished. Run: app.py check")
        return 1
    for e in agent.chat(b, [{"role": "user", "text": words or "Anything. You choose."}], mode=mode):
        card = e["card"] if e["type"] == "card" else card
        if e["type"] in ("text", "error"):
            print(e["text"])
    if card and mode == "propose" and sys.stdin.isatty() and input("\nAdd it to the list? y/N ").strip().lower() in ("y", "yes"):
        print("Added as", b.add_idea(card["title"], card["page"], card["audience"], [t["id"] for t in card["tests"]], card["why"])["id"])
    return 0 if card else 1


def main():
    if sys.argv[1:] == ["check"]:
        sys.exit(check())
    if sys.argv[1:] == ["advise"]:
        sys.exit('Describe the idea: app.py advise "let people buy without an account"')
    if sys.argv[1:2] in (["advise"], ["propose"]):
        sys.exit(consult(sys.argv[1], " ".join(sys.argv[2:])))
    if sys.argv[1:2] == ["rank"]:
        sys.exit(rank(*sys.argv[2:3]))
    port = int(os.environ.get("PORT", "8766"))
    NOW["ts"] = time.time()
    run_soon()
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"Experiment Proposer on http://127.0.0.1:{port}  (Ctrl+C to stop)")
    Server(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
