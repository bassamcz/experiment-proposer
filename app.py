"""Experiment Proposer app: this week's ranked briefs, approve or reject, hand-off to your own AI.

  .venv/bin/python app.py            then open http://127.0.0.1:8766
  PORT=9000 .venv/bin/python app.py

Setup is done by your AI agent with INSTALL-WITH-AI.md: it writes proposer.local.yaml.
For agents (plain JSON, no SDK):
  GET  /api/briefs     ranked briefs with evidence, estimate, decision and a ready prompt
  POST /api/decide     {"id": "I12", "status": "approved" | "rejected" | "waiting"}
  POST /api/run        re-rank now (the app also re-ranks every run_every_days)
Nothing runs an experiment. Approving only records the decision.
"""
import datetime as dt
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

import evidence
import llm
import page
import proposer

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, "proposer.local.yaml")
STATE = os.path.join(HERE, ".proposer", "decisions.json")
LOCK = threading.Lock()
NOW = {}  # last run: briefs, meta, error, ts


def load_config():
    cfg = yaml.safe_load(open(os.path.join(HERE, "proposer.yaml")))
    if os.path.exists(LOCAL):
        cfg.update(yaml.safe_load(open(LOCAL)) or {})
    return cfg


def decisions():
    return json.load(open(STATE)) if os.path.exists(STATE) else {}


def stamp():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def run():
    """Read the folder, judge every idea, rank. Errors are shown on the page, not raised."""
    with LOCK:
        try:
            cfg = load_config()
            folder = os.path.join(HERE, os.path.expanduser(cfg["data_dir"]))
            w = evidence.load(folder)
            if cfg["judge"] == "llm":
                llm.PROVIDER, llm.MODEL = cfg["provider"], cfg["model"]
                if not os.path.abspath(folder).startswith(os.path.join(HERE, "worlds") + os.sep):
                    # your own data: replies (which quote your tests) go to a git-ignored cache with its own budget
                    llm.CACHE = os.path.join(HERE, ".proposer", "llm_cache.json")
                    llm.BUDGETS = {**llm.BUDGETS, cfg["model"]: cfg.get("llm_budget_usd", 2.0)}
                judged = proposer.judge_llm(w, live=True)  # a cached reply costs nothing; a new one calls the API
                judge = cfg["model"]
            else:
                judged, judge = proposer.judge_rules(w), "rules"
            NOW.update(briefs=proposer.briefs(w, judged), error="", ts=time.time(), cfg=cfg,
                       meta={"source": cfg["data_dir"], "judge": judge, "run_at": stamp(), "port": int(os.environ.get("PORT", "8766"))})
        except Exception as e:  # a broken CSV must not stop the app
            NOW.update(error=f"{type(e).__name__}: {e}", ts=time.time())


def scheduler():
    while True:
        time.sleep(60)
        days = (NOW.get("cfg") or load_config()).get("run_every_days", 7)
        if time.time() - NOW.get("ts", 0) >= days * 86400:
            run()


def briefs_json():
    d = decisions()
    return [b | {"decision": d.get(b["id"], {"status": "waiting"}), "prompt": page.ai_prompt(b)} for b in NOW.get("briefs", [])]


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, ctype="text/html; charset=utf-8", code=200):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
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
        if path == "/api/briefs":
            return self.json(briefs_json())
        if path == "/":
            if NOW.get("error"):
                return self.reply(f"<p>Last run failed: {page.html.escape(NOW['error'])}. Ask your AI to fix proposer.local.yaml (INSTALL-WITH-AI.md).</p>")
            return self.reply(page.render(NOW["briefs"], decisions(), NOW["meta"]))
        return self.reply("not found", "text/plain", 404)

    def do_POST(self):
        if self.refused(post=True):
            return
        if self.path == "/api/run":
            run()
            return self.json({"ok": not NOW.get("error"), "message": NOW.get("error") or "ranked"})
        if self.path == "/api/decide":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            ids = {b["id"] for b in NOW.get("briefs", [])}
            if body.get("id") not in ids or body.get("status") not in ("approved", "rejected", "waiting"):
                return self.json({"error": "unknown id or status"}, 400)
            with LOCK:
                d = decisions()
                if body["status"] == "waiting":
                    d.pop(body["id"], None)
                else:
                    d[body["id"]] = {"status": body["status"], "at": stamp()}
                os.makedirs(os.path.dirname(STATE), exist_ok=True)
                json.dump(d, open(STATE, "w"), indent=1)
            return self.json({"ok": True})
        return self.json({"error": "not found"}, 404)

    def log_message(self, *a):
        pass


def main():
    port = int(os.environ.get("PORT", "8766"))
    run()
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"Experiment Proposer on http://127.0.0.1:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
