"""Everything the team knows about its experiments, in one read-only place.

  past tests, ideas, releases, reach      four tables (evidence.COLUMNS), from CSVs, GrowthBook, Asana, Jira or your database
  documents                               decks, Confluence pages, tickets, notes
  your database                           DuckDB, SQLite, Postgres or a folder of CSV and Parquet files
  the North Star                          the long-term goal every suggestion is measured against

The web page, the chat and the MCP server all answer from this one object, so they cannot disagree.
"""
import datetime as dt
import glob
import json
import math
import os
import re
import threading
import urllib.parse

import duckdb
import pandas as pd
import yaml

import evidence
import llm
import proposer
import sources

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, "proposer.local.yaml")
HOME = os.path.join(HERE, ".proposer")  # git ignores it: decisions, goal, saved ideas, synced data, caches
MAX_SQL_ROWS, SQL_SECONDS = 200, 20
LOCK = threading.RLock()


def home(*parts):
    return os.path.join(HOME, *parts)


def read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        return json.load(open(path))
    except ValueError:  # half-written or edited by hand: keep it for a look, go on without it
        os.replace(path, path + ".broken")
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1, default=str)
    os.replace(tmp, path)  # never half a file


def load_config():
    """proposer.yaml, then proposer.local.yaml (written by your AI), then what was set on the page."""
    cfg = yaml.safe_load(open(os.path.join(HERE, "proposer.yaml")))
    if os.path.exists(LOCAL):
        try:
            cfg.update(yaml.safe_load(open(LOCAL)) or {})
        except (yaml.YAMLError, ValueError, TypeError) as e:
            cfg["problem"] = f"proposer.local.yaml could not be read, so it was skipped: {' '.join(str(e).split())[:200]}"
    page = read_json(home("settings.json"), {})
    merged = {**(cfg.get("sources") or {}), **page.pop("sources", {})}
    return cfg | page | {"sources": merged}


def save_settings(change):
    with LOCK:
        s = read_json(home("settings.json"), {})
        for k, v in change.items():
            s[k] = {**s.get(k, {}), **v} if isinstance(v, dict) else v
        write_json(home("settings.json"), s)


# ---------- SQL ----------

BLOCKED = re.compile(r"\b(duckdb_\w+|pragma_\w+|postgres_query|postgres_execute|mysql_query|mysql_execute|sqlite_query|getenv|read_\w+|glob|which_secret)\"?\s*\(", re.I)  # second lock; the first is enable_external_access = false


def has_password(target):
    return bool(urllib.parse.urlparse(target).password or re.search(r"pass(word|file)?\s*=", target, re.I))


class Database:
    """One in-memory DuckDB. Your own database is attached read-only next to the tables of this app."""

    def __init__(self, tables, target=None):
        self.con = duckdb.connect()
        self.notes, self.schema = {}, []
        for name, df in tables.items():
            self.con.register("_df", df)
            self.con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM _df')
            self.con.unregister("_df")
        if target:
            try:
                self.attach(target)
            except duckdb.Error as e:  # DuckDB repeats the address, which can hold a login: never pass that on
                raise ValueError(f"could not open the database ({type(e).__name__}). Check the address, the login and that it is running.") from None
        self.con.execute("SET memory_limit = '2GB'")
        self.con.execute("SET enable_external_access = false")
        self.con.execute("SET lock_configuration = true")
        self.lock = threading.Lock()
        self.schema = self.con.execute("""SELECT CASE WHEN table_catalog = 'memory' THEN table_name ELSE table_catalog || '.' || table_schema || '.' || table_name END,
            string_agg(column_name || ' ' || lower(data_type), ', ' ORDER BY ordinal_position) FROM information_schema.columns GROUP BY ALL ORDER BY 1""").fetchall()

    def attach(self, target):
        target = os.path.expanduser(target)
        path = target if os.path.isabs(target) else os.path.join(HERE, target)
        if re.match(r"postgres(ql)?://", target):
            if has_password(target):
                raise ValueError("leave the password out of the address and set PGPASSWORD instead")
            self.con.execute("INSTALL postgres; LOAD postgres")
            self.con.execute(f"ATTACH '{quote(target)}' AS db (TYPE postgres, READ_ONLY)")
        elif os.path.isdir(path):
            for f in sorted(glob.glob(os.path.join(path, "*.csv")) + glob.glob(os.path.join(path, "*.parquet"))):
                name = re.sub(r"\W+", "_", os.path.splitext(os.path.basename(f))[0].lower())
                self.con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM \'{quote(f)}\'')
        elif os.path.isfile(path):
            kind = "TYPE sqlite, " if re.search(r"\.(sqlite3?|db)$", path, re.I) else ""
            if kind:
                self.con.execute("INSTALL sqlite; LOAD sqlite")
            self.con.execute(f"ATTACH '{quote(path)}' AS db ({kind}READ_ONLY)")
        else:
            raise ValueError(f"no database at {target}")

    def query(self, sql, limit=MAX_SQL_ROWS):
        """One SELECT, at most `limit` rows, at most SQL_SECONDS. Raises ValueError with a plain reason."""
        try:
            found = self.con.extract_statements(sql)
        except duckdb.Error as e:
            raise ValueError(str(e)) from None
        if len(found) != 1 or found[0].type != duckdb.StatementType.SELECT or BLOCKED.search(sql):
            raise ValueError("Only one SELECT on the listed tables is allowed.")
        with self.lock:
            timer = threading.Timer(SQL_SECONDS, self.con.interrupt)
            timer.start()
            try:
                cur = self.con.execute(sql)
                cols, rows = [d[0] for d in cur.description], cur.fetchmany(limit + 1)
            except duckdb.InterruptException:
                raise ValueError(f"stopped after {SQL_SECONDS} seconds: ask for less data") from None
            except duckdb.Error as e:
                raise ValueError(str(e)) from None
            finally:
                timer.cancel()
        return {"columns": cols, "rows": [[clean(v) for v in r] for r in rows[:limit]], "more_rows": len(rows) > limit}


def quote(s):
    return s.replace("'", "''")


def clean(v):
    if isinstance(v, float):
        return None if math.isnan(v) or math.isinf(v) else round(v, 6)
    if v is None or isinstance(v, (int, bool)):
        return v
    s = str(v)
    return s if len(s) <= 2000 else s[:2000] + "... (cut)"


# ---------- the store ----------

def reach_from_tests(e):
    """Traffic of a page when reach has no row for it: the average week and the control conversion of its own past tests."""
    if e.empty:
        return pd.DataFrame(columns=evidence.COLUMNS["reach"])
    weeks = ((pd.to_datetime(e.end, format="mixed") - pd.to_datetime(e.start, format="mixed")).dt.days / 7).clip(lower=1)
    t = e.assign(w=(e.users_control + e.users_variant) / weeks)
    g = t.groupby(["surface", "segment"]).agg(weekly_sessions=("w", "mean"), o=("orders_control", "sum"), u=("users_control", "sum")).reset_index()
    return g.assign(conversion=g.o / g.u)[evidence.COLUMNS["reach"]]


class Brain:
    """Load everything. live=True may call the AI to judge new ideas; otherwise only saved judgements are used."""

    def __init__(self, live=False, bare=False):
        self.cfg = cfg = load_config()
        self.errors, self.loaded_at = [], dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        src = {} if bare else cfg["sources"]
        if cfg.get("problem"):
            self.errors.append(cfg["problem"])
        synced = {n: read_json(home("sources", f"{n}.json"), None) for n in sources.CONNECTORS if n in src}
        files_docs, files_tables, extra, errs = sources.read_folder("" if bare else home("files"))
        self.errors += errs
        folder = os.path.join(HERE, os.path.expanduser(cfg["data_dir"])) if cfg.get("data_dir") and not bare else ""
        self.synced = {n: s for n, s in synced.items() if s}
        tables = {n: list(files_tables.get(n, [])) for n in evidence.COLUMNS}
        if folder:
            for n in evidence.COLUMNS:
                p = os.path.join(folder, f"{n}.csv")
                if os.path.exists(p):
                    tables[n].append(pd.read_csv(p))
        for s in self.synced.values():
            for n in ("experiments", "ideas"):
                if s.get(n):
                    tables[n].append(pd.DataFrame(s[n]))
        docs = files_docs + [d for s in self.synced.values() for d in s.get("docs", [])]
        doc_dir = "" if bare else os.path.expanduser(cfg.get("documents_dir") or "")
        more, _, _, errs = sources.read_folder(doc_dir) if doc_dir else ([], {}, {}, [])
        self.docs, self.errors = docs + more, self.errors + errs

        target, self.extra = src.get("database", {}).get("target"), extra
        self._from_database(tables, target, src.get("database", {}).get("queries") or {})
        frames = {n: pd.concat(t, ignore_index=True) if t else pd.DataFrame(columns=c) for (n, c), t in zip(evidence.COLUMNS.items(), tables.values())}
        self.w, self.unplaced = self._place(frames)
        # nothing is ranked or sent to an AI before all three parts of the setup are there
        self.ready = bool(len(self.w["experiments"]) and (target or cfg.get("skip_database")) and cfg.get("ai_tested"))
        self._judge(live and self.ready)
        self._open(target, extra)
        self._review(live and self.ready)

    def _from_database(self, tables, target, queries):
        """`queries` (in proposer.local.yaml) are SELECTs that shape your own tables into the four this app needs."""
        if not (target and queries):
            return
        try:
            db = Database({}, target)
        except (duckdb.Error, ValueError):
            return  # _open tries the same address and reports it
        for n, sql in queries.items():
            try:
                r = db.query(sql, limit=100_000)
                tables[n].append(pd.DataFrame(r["rows"], columns=r["columns"]))
            except (ValueError, KeyError) as e:
                self.errors.append(f"Database query for {n}: {e}")

    def _place(self, f):
        """Check the tables, fill missing reach from the tests themselves, put ideas without a known page aside."""
        e = f["experiments"]
        for n in ("experiments", "ideas"):  # the same id from two places would be counted twice
            twice = sorted(set(f[n].id[f[n].id.duplicated()].astype(str))) if "id" in f[n] else []
            if twice:
                self.errors.append(f"These ids appear twice in your {'past tests' if n == 'experiments' else 'ideas'}, only the first one is used: {', '.join(twice[:10])}")
        for c in ("users_control", "users_variant", "orders_control", "orders_variant"):
            if c in e:
                e[c] = pd.to_numeric(e[c], errors="coerce")
        r = f["reach"]
        if not r.empty and set(evidence.COLUMNS["reach"]) <= set(r.columns):
            for c in ("weekly_sessions", "conversion"):
                r[c] = pd.to_numeric(r[c], errors="coerce")
            ok = (r.weekly_sessions > 0) & (r.conversion > 0) & (r.conversion < 0.95)
            if (~ok).any():
                self.errors.append(f"{int((~ok).sum())} pages left out of reach: they need visits, and a conversion between 0 and 0.95")
            f["reach"] = r[ok].assign(segment=r.segment.fillna("all").astype(str), surface=r.surface.astype(str)).reset_index(drop=True)
        if not e.empty and set(evidence.COLUMNS["experiments"]) <= set(e.columns):
            e["segment"] = e.segment.fillna("all").astype(str)
            ok = ((e.users_control > 0) & (e.users_variant > 0) & (e.orders_control > 0) & (e.orders_control <= e.users_control)
                  & (e.orders_variant >= 0) & (e.orders_variant <= e.users_variant) & e.surface.notna() & e.title.notna()
                  & pd.to_datetime(e.start, errors="coerce", format="mixed").notna() & pd.to_datetime(e.end, errors="coerce", format="mixed").notna())
            if (~ok).any():
                self.errors.append(f"Past tests left out, because a date, page, user or order number is missing or impossible: {', '.join(e.id[~ok].astype(str)[:10])}")
            f["experiments"] = e = e[ok].reset_index(drop=True)
            have = set(zip(f["reach"].surface, f["reach"].segment))
            guess = reach_from_tests(e)
            new = pd.Series([k not in have for k in zip(guess.surface, guess.segment)], index=guess.index, dtype=bool)
            guess = guess[new & (guess.conversion < 0.95)]
            f["reach"] = guess if f["reach"].empty else f["reach"] if guess.empty else pd.concat([f["reach"], guess], ignore_index=True)
        for n in ("experiments", "ideas"):
            f[n] = f[n].drop_duplicates("id").assign(id=lambda d: d.id.astype(str)).reset_index(drop=True)
        i = f["ideas"]
        if not i.empty:
            i["title"] = i.title.fillna("(no title)").astype(str)
            i["surface"] = i.surface.fillna("").astype(str)
            i["segment"] = i.segment.fillna("all").astype(str)
            known = set(zip(f["reach"].surface, f["reach"].segment))
            pages = {a for a, _ in known}
            # a ticket with no page label: use a known page name if its title has one
            i["surface"] = [s or next((p for p in sorted(pages) if p.lower() in t.lower().split()), "") for s, t in zip(i.surface, i.title)]
            ok = pd.Series([k in known for k in zip(i.surface, i.segment)], index=i.index)
            unplaced, f["ideas"] = i[~ok].to_dict("records"), i[ok].reset_index(drop=True)
        else:
            unplaced = []
        return evidence.prepare(f) | {"name": "brain"}, unplaced

    def _judge(self, live):
        cfg, w = self.cfg, self.w
        added = [a for a in read_json(home("added.json"), []) if not a.get("demo") and (a["surface"], a["segment"]) in set(zip(w["reach"].surface, w["reach"].segment))]
        judged, self.judge, self.pack, self.asked = [], "rules", "", []
        if not w["ideas"].empty:
            judged, self.pack, self.asked = None, evidence.pack_text(w), list(w["ideas"].id)
            if cfg["judge"] == "llm":
                import agent
                provider, model = agent.pick(cfg)
                if provider:
                    def setup():
                        llm.PROVIDER, llm.MODEL = provider, model
                        llm.CACHE = home("llm_cache.json")
                        llm.BUDGETS = {**llm.BUDGETS, model: cfg.get("llm_budget_usd", 2.0)}
                    try:
                        with LOCK:
                            setup()
                            judged = proposer.judge_llm(w, live=False)
                            if judged is None and provider == "own-agent":
                                if cfg.get("ai_tested"):
                                    raise RuntimeError("your own AI agent has not seen the newest ideas or tests. Ask it to rank them again.")
                                live = False
                            if judged is None and live:
                                llm.check_budget()
                        if judged is None and live:
                            p = llm.prompt(self.pack)
                            try:
                                answer = llm.fetch(p, provider, model, agent.api_key(provider))  # can take a minute: no lock, or every page would wait for it
                            except Exception as e:
                                agent.remember(provider, str(e))
                                raise
                            agent.remember(provider)
                            with LOCK:
                                setup()
                                llm._save(llm._key(p) + ("" if answer[0] else " empty"), *answer)  # an empty answer still cost money
                                if not answer[0]:
                                    raise RuntimeError("it gave no complete answer. Try again, or connect another AI")
                                judged = proposer.judge_llm(w, live=False)
                        self.judge = model if judged is not None else "rules"
                    except Exception as e:  # no key, no network, budget used up: rank with the rules and say so
                        self.errors.append(f"The AI could not judge the ideas, so simple rules ranked them: {e}")
            if judged is None:
                judged, self.judge = proposer.judge_rules(w), "rules"
        if added:
            rows = pd.DataFrame([{c: a[c] for c in evidence.COLUMNS["ideas"]} for a in added])
            w["ideas"] = rows if w["ideas"].empty else pd.concat([w["ideas"], rows], ignore_index=True)
            judged = judged + [{"id": a["id"], "related": a["related"], "duplicate_of": "", "shipped": False, "why": a["why"]} for a in added]
        self.briefs = proposer.briefs(w, judged) if judged else []
        said = {j["id"]: j.get("lift_mid") or 0 for j in judged}
        for b in self.briefs:
            if said.get(b["id"], 0) * (b["lift_mid"] or 0) < 0:  # the AI's sentence argues for a loss, its own tests say a win (or the other way round): show the tests only
                b["estimate"]["why"] = ""
            b["group"] = group(b)
        order = {"suggested": 0, "unknown": 1, "not_now": 2, "too_small": 3, "done": 4}
        self.briefs.sort(key=lambda b: (order[b["group"]], b["rank"]))
        for n, b in enumerate(self.briefs, 1):
            b["rank"] = n

    def _review(self, live):
        import agent
        self.review, self.unread = {}, 0
        try:
            self.review = agent.review(self, live)
        except Exception as e:  # nice to have: the list works without it
            self.errors.append(f"The suggestions were not checked against your documents: {e}")

    def _open(self, target, extra):
        rank = [{"place": b["rank"], "id": b["id"], "title": b["title"], "page": b["surface"], "audience": b["segment"], "status": b["group"],
                 "guess_extra_orders_week": b["estimate"]["extra_orders_week"][1], "guess_low": b["estimate"]["extra_orders_week"][0],
                 "guess_high": b["estimate"]["extra_orders_week"][2], "weeks_to_test": math.ceil(b["estimate"]["weeks_to_test_5pct"]),
                 "related_tests": ", ".join(b["cited"])} for b in self.briefs]
        own = {n: pd.concat(t, ignore_index=True) for n, t in extra.items()}
        own |= {"past_tests": self.w["experiments"], "ideas": self.w["ideas"], "releases": self.w["shipped"], "reach": self.w["reach"]}
        if rank:
            own["suggestions"] = pd.DataFrame(rank)
        try:
            self.db, self.db_ok = Database(own, target), bool(target)
        except (duckdb.Error, ValueError) as e:
            self.errors.append(f"Database: {e}")
            self.db, self.db_ok = Database(own), False

    # ---------- what the page, the chat and MCP ask for ----------

    def decisions(self):
        return read_json(home("decisions.json"), {})

    def goal(self):
        g = read_json(home("goal.json"), None)
        if g:
            g["gap"] = round(g["target"] - g["now"], 10)
        return g

    def orders_now(self):
        """Weekly orders today, for the goal form: the page most buyers pass."""
        r = self.w["reach"]
        return 0 if r.empty else round(float((r.weekly_sessions * r.conversion).max()))

    def share(self, b, g=None):
        """How far one suggestion could move the goal: (low, mid, high) in goal units and the mid as a share of the gap."""
        g = g or self.goal()
        eo = b["estimate"]["extra_orders_week"]
        if not g or not eo or g["gap"] <= 0:
            return None
        move = [x * g.get("per_order", 1) for x in eo]
        return {"low": move[0], "mid": move[1], "high": move[2], "gap_share": move[1] / g["gap"]}

    def brief(self, i):
        return next((b for b in self.briefs if b["id"] == i), None)

    def search(self, text, n=6):
        """Documents that share the rarest words with the question. Plain word matching, no model."""
        ask = proposer.words(text)
        bags = [proposer.words(f"{d['title']} {d['text']}") for d in self.docs]
        idf = {w: math.log(1 + len(bags) / c) for w in ask if (c := sum(w in b for b in bags))}
        hits = sorted(((sum(idf[w] for w in ask & b if w in idf), d) for b, d in zip(bags, self.docs)), key=lambda x: -x[0])
        return [d | {"score": round(s, 2)} for s, d in hits[:n] if s > 0]

    def size(self, surface, segment, related):
        """Estimate for an idea that is not in the list yet. Same math as every other suggestion."""
        e = self.w["experiments"].set_index("id")
        missing = [r for r in related if r not in e.index]
        if missing:
            raise ValueError(f"no past test with id {', '.join(missing)}")
        try:
            weekly, conv = evidence.reach_of(self.w, surface, segment)
        except KeyError:
            raise ValueError("no traffic numbers for that page and audience. Known: " + "; ".join(
                f"{a} / {b}" for a, b in zip(self.w["reach"].surface, self.w["reach"].segment))) from None
        lift = proposer.shrink([r for r in e.loc[related].reset_index().itertuples()])
        return {"weekly_sessions": weekly, "conversion": conv, "guess_lift": lift, "guess_extra_orders_week": [weekly * conv * x for x in lift],
                "weeks_to_test": math.ceil(evidence.weeks_to_test(weekly, conv)),
                "note": "A guess from past tests, pulled toward zero. No related tests means a wide range around zero."}

    def add_idea(self, title, surface, segment, related, why):
        title = " ".join(str(title).split())[:140]
        if not title:
            raise ValueError("the idea needs a title")
        sized = self.size(surface, segment, related)
        with LOCK:
            rows = read_json(home("added.json"), [])
            new = {"id": f"N{max([int(r['id'][1:]) for r in rows], default=0) + 1:02}", "title": title, "surface": surface, "segment": segment,
                   "related": related, "why": " ".join(str(why).split())[:400], "at": self.loaded_at}
            write_json(home("added.json"), rows + [new])
        return new | {"estimate": sized}


def group(b):
    if b["duplicate_of"] or b["shipped"]:
        return "done"
    if not b["testable"]:
        return "too_small"
    if not b["cited"]:
        return "unknown"
    return "suggested" if (b["lift_mid"] or 0) > 0 else "not_now"


def stamp():
    """Changes when anything the brain reads has changed, so long-running programs know when to reload."""
    files = [LOCAL, os.path.join(HERE, "proposer.yaml")] + [p for p in glob.glob(os.path.join(HOME, "**", "*"), recursive=True) if not p.endswith(("decisions.json", "chat_spend.json", "ai.json", ".tmp"))]
    return tuple(sorted((p, os.path.getmtime(p)) for p in files if os.path.exists(p)))


def sync(name, cfg=None):
    """Pull one connector now and keep the copy on this machine."""
    cfg = cfg or load_config()["sources"].get(name)
    if not cfg:
        raise ValueError(f"{name} is not set up")
    try:
        got = sources.CONNECTORS[name](cfg)
    except KeyError as e:
        raise ValueError(f"the setting or answer is missing {e}") from None
    got["at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    write_json(home("sources", f"{name}.json"), got)
    return got


def host(url):
    return urllib.parse.urlparse(url).hostname or url
