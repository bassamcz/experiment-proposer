"""Where the data comes from. Every connector only reads, and each returns the same small shapes:

  experiments  rows with evidence.COLUMNS["experiments"]
  ideas        rows with id, title, surface, segment (surface "" when the page is unknown)
  docs         {"id", "source", "title", "text"}

GrowthBook (past tests), Jira (ideas), Confluence (pages), and files: pptx, docx, pdf, md, txt, csv.
Tokens come from an environment variable or the macOS Keychain, never from a config file:
  security add-generic-password -s experiment-proposer -a GROWTHBOOK_API_KEY -w
"""
import base64
import html
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from xml.etree import ElementTree

import pandas as pd

import evidence

TOKENS = {"growthbook": "GROWTHBOOK_API_KEY", "asana": "ASANA_ACCESS_TOKEN", "jira": "ATLASSIAN_API_TOKEN", "confluence": "ATLASSIAN_API_TOKEN",
          "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
DOC_TYPES = (".pptx", ".docx", ".pdf", ".md", ".txt")
MAX_PAGES = 20  # shortcut: at most 20 pages of 100 items per connector, raise it if a team has more


def security(*args, stdin=None):
    """The Mac's Keychain tool. The one place that touches the Keychain."""
    return subprocess.run(["security", *args], input=stdin, capture_output=True, text=True)


def saved(source):
    """Is there a saved token? Looks it up without reading the secret."""
    return sys.platform == "darwin" and security("find-generic-password", "-s", "experiment-proposer", "-a", TOKENS[source]).returncode == 0


def forget_token(source):
    if saved(source) and security("delete-generic-password", "-s", "experiment-proposer", "-a", TOKENS[source]).returncode:
        raise ValueError("The Keychain did not remove the key. Is it locked?")


def token(source, cfg):
    name = TOKENS[source]
    if cfg.get("token"):  # just typed on the Connections page, not saved yet
        return cfg["token"]
    if os.environ.get(name):
        return os.environ[name]
    if sys.platform == "darwin":
        r = security("find-generic-password", "-s", "experiment-proposer", "-a", name, "-w")
        if r.returncode == 0:
            return r.stdout.strip()
    raise ValueError(f"No token found. Paste it in the form, or set {name}.")


def check_token(source, value):
    """Can this be saved at all? Asked before a key is tried, because trying an AI key costs money."""
    if not re.fullmatch(r"[\w.=:/+~%@|-]{8,2000}", value, re.ASCII):
        raise ValueError("this does not look like a key or token. Copy it again, without spaces")
    if sys.platform != "darwin":
        raise ValueError(f"only a Mac can keep it for you. Set {TOKENS[source]} before you start the app")


def save_token(source, value):
    """Into the Mac's Keychain, over stdin so it never shows up in the list of running programs."""
    check_token(source, value)
    r = security("-i", stdin=f'add-generic-password -U -s experiment-proposer -a {TOKENS[source]} -w "{value}"\n')
    if r.returncode or r.stderr.strip():
        raise ValueError("the Keychain did not take the token. Is it locked?")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could carry the token to another host, so it is an error instead."""
    def redirect_request(self, *a, **k):
        return None


def get(url, headers):
    if not url.startswith("https://") and urllib.parse.urlparse(url).hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("The address must start with https://")
    try:
        with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, headers=headers), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        why = {401: "the token was refused", 403: "this token may not read that", 404: "nothing found at that address"}.get(e.code, "the server said no")
        raise ValueError(f"{why} ({e.code})") from None
    except urllib.error.URLError as e:
        raise ValueError(f"could not reach {urllib.parse.urlparse(url).hostname}: {e.reason}") from None
    except json.JSONDecodeError:
        raise ValueError("the answer was not JSON: check the address") from None


def atlassian(cfg, source):
    return {"Authorization": "Basic " + base64.b64encode(f"{cfg['email']}:{token(source, cfg)}".encode()).decode(), "Accept": "application/json"}


def tag_value(tags, key):
    """`page:cart` in a list of tags or labels gives `cart`."""
    return next((t.split(":", 1)[1].strip().lower() for t in tags if t.lower().startswith(key + ":")), "")


def verdict(uc, uv, oc, ov):
    pc, pv = oc / uc, ov / uv
    p = (oc + ov) / (uc + uv)
    se = (p * (1 - p) * (1 / uc + 1 / uv)) ** 0.5
    z = (pv - pc) / se if se else 0
    return "won" if z > evidence.Z95 else "lost" if z < -evidence.Z95 else "inconclusive"


# ---------- connectors ----------

def growthbook(cfg):
    """Stopped tests with their latest result. Pages come from a tag like `page:cart`, audiences from `audience:email`."""
    base, head = cfg.get("url", "https://api.growthbook.io").rstrip("/"), {"Authorization": f"Bearer {token('growthbook', cfg)}"}

    def pages(path, key):
        offset, out = 0, []
        for _ in range(MAX_PAGES):
            r = get(f"{base}/api/v1/{path}&limit=100&offset={offset}", head)
            out += r[key]
            if not r.get("hasMore"):
                break
            offset = r["nextOffset"]
        return out

    tests = {e["id"]: e for e in pages("experiments?status=stopped", "experiments") if e.get("status", "stopped") == "stopped"}
    rows, skipped = {}, 0
    for res in pages("experiments/results?status=stopped", "experimentResults"):
        e = tests.get(res["experimentId"])
        overall = next((x for x in res.get("results", []) if x.get("dimension") in ("", "All", None)), None) or (res.get("results") or [None])[0]
        if not e or not overall:
            continue
        goals = [g["metricId"] for g in (e.get("settings") or {}).get("goals", [])]
        want = cfg.get("metric") or (goals[0] if goals else None)
        metric = next((m for m in overall["metrics"] if want in (m["metricId"], m.get("metricName"))), None)
        arms = [(v["variationId"], v["users"], (v.get("analyses") or [{}])[0].get("numerator")) for v in (metric or {}).get("variations", [])]
        if len(arms) < 2 or any(not u or n is None or n < 0 or n > u for _, u, n in arms) or not arms[0][2]:
            skipped += 1  # revenue and other non yes/no metrics cannot be read as a conversion
            continue
        names = {v["variationId"]: v["name"] for v in e.get("variations", [])}
        phase = (e.get("phases") or [{}])[-1]
        for k, (vid, users, orders) in enumerate(arms[1:], 1):
            many = len(arms) > 2
            rows[e["id"] + (f"-{k}" if many else "")] = {
                "id": e["id"] + (f"-{k}" if many else ""), "title": e["name"] + (f" ({names.get(vid, k)})" if many else ""),
                "surface": tag_value(e.get("tags", []), "page") or "site", "segment": tag_value(e.get("tags", []), "audience") or "all",
                "start": (phase.get("dateStarted") or "")[:10], "end": (phase.get("dateEnded") or "")[:10],
                "users_control": arms[0][1], "users_variant": users, "orders_control": arms[0][2], "orders_variant": orders,
                "verdict": verdict(arms[0][1], users, arms[0][2], orders)}
    docs = [{"id": e["id"], "source": "GrowthBook", "title": e["name"], "text": f"{e.get('hypothesis') or ''}\n{e.get('description') or ''}".strip()}
            for e in tests.values() if e.get("hypothesis") or e.get("description")]
    note = f"{skipped} skipped: their main metric is not a yes/no conversion" if skipped else ""
    return {"experiments": list(rows.values()), "docs": docs, "note": note}


def adf_text(node):
    """Plain text of Atlassian's rich text JSON."""
    if isinstance(node, dict):
        return node.get("text", "") + " ".join(filter(None, (adf_text(c) for c in node.get("content", []))))
    return str(node or "")


def jira(cfg):
    """Tickets matching a JQL query become ideas. The page comes from a label like `page:cart`."""
    base, head, out, docs, nxt = cfg["url"].rstrip("/"), atlassian(cfg, "jira"), [], [], None
    for _ in range(MAX_PAGES):
        q = {"jql": cfg["jql"], "maxResults": 100, "fields": "summary,labels,description"} | ({"nextPageToken": nxt} if nxt else {})
        r = get(f"{base}/rest/api/3/search/jql?{urllib.parse.urlencode(q)}", head)
        for i in r.get("issues", []):
            f = i["fields"]
            out.append({"id": i["key"], "title": f["summary"], "surface": tag_value(f.get("labels") or [], "page"),
                        "segment": tag_value(f.get("labels") or [], "audience") or "all"})
            if f.get("description"):
                docs.append({"id": i["key"], "source": "Jira", "title": f"{i['key']} {f['summary']}", "text": adf_text(f["description"])})
        nxt = r.get("nextPageToken")
        if not nxt:
            break
    return {"ideas": out, "docs": docs, "note": ""}


def asana(cfg):
    """Open tasks of one project become ideas. The page comes from a tag like `page:cart`."""
    link = re.search(r"/project/(\d+)", cfg["project"]) or re.search(r"/0/(\d+)", cfg["project"]) or re.fullmatch(r"(\d+)", cfg["project"])
    if not link:
        raise ValueError("paste the link of one project, as your browser shows it")
    base, head, out, docs, offset = cfg.get("url", "https://app.asana.com").rstrip("/"), {"Authorization": f"Bearer {token('asana', cfg)}"}, [], [], None
    for _ in range(MAX_PAGES):
        q = {"limit": 100, "completed_since": "now", "opt_fields": "name,notes,tags.name"} | ({"offset": offset} if offset else {})
        r = get(f"{base}/api/1.0/projects/{link[1]}/tasks?{urllib.parse.urlencode(q)}", head)
        for t in r["data"]:
            if not (t.get("name") or "").strip():
                continue
            tags = [x.get("name") or "" for x in t.get("tags") or []]
            out.append({"id": f"A{t['gid']}", "title": t["name"], "surface": tag_value(tags, "page"), "segment": tag_value(tags, "audience") or "all"})
            if t.get("notes"):
                docs.append({"id": f"A{t['gid']}", "source": "Asana", "title": t["name"], "text": t["notes"]})
        offset = (r.get("next_page") or {}).get("offset")
        if not offset:
            break
    return {"ideas": out, "docs": docs, "note": ""}


def strip_tags(s):
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"</(p|h\d|li|tr)>|<br ?/?>", "\n", s)))).strip()


def confluence(cfg):
    """Every page of one space, as searchable text."""
    base, head = cfg["url"].rstrip("/").removesuffix("/wiki"), atlassian(cfg, "confluence")
    spaces = get(f"{base}/wiki/api/v2/spaces?{urllib.parse.urlencode({'keys': cfg['space']})}", head)["results"]
    if not spaces:
        raise ValueError(f"no space with the key {cfg['space']}")
    url, docs = f"{base}/wiki/api/v2/spaces/{spaces[0]['id']}/pages?body-format=storage&limit=100", []
    for _ in range(MAX_PAGES):
        r = get(url, head)
        docs += [{"id": f"C{p['id']}", "source": "Confluence", "title": p["title"],
                  "text": strip_tags(((p.get("body") or {}).get("storage") or {}).get("value") or "")} for p in r["results"]]
        nxt = (r.get("_links") or {}).get("next")
        if not nxt:
            break
        if not nxt.startswith("/wiki/"):  # base + ".evil.com/" would be another host, and would get the token
            raise ValueError("the answer pointed to an address outside your Confluence")
        url = base + nxt
    return {"docs": docs, "note": ""}


CONNECTORS = {"growthbook": growthbook, "asana": asana, "jira": jira, "confluence": confluence}


# ---------- files ----------

def office_text(data, pattern):
    """Text of a .pptx or .docx, one string per slide or document part."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = sorted((n for n in z.namelist() if re.fullmatch(pattern, n)), key=lambda n: int(re.sub(r"\D", "", n) or 0))
        out = []
        for n in parts:
            if z.getinfo(n).file_size > 50_000_000:
                raise ValueError("too large to read")
            paras = [p for p in ElementTree.fromstring(z.read(n)).iter() if p.tag.endswith("}p")]
            out.append("\n".join(filter(None, ("".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")) for p in paras))))
        return out


def read_file(name, data):
    """One file as a list of docs: one per slide, PDF page or markdown section."""
    ext = os.path.splitext(name)[1].lower()
    if ext == ".pptx":
        parts = [(f"{name}, slide {n}", t) for n, t in enumerate(office_text(data, r"ppt/slides/slide\d+\.xml"), 1)]
    elif ext == ".docx":
        parts = [(name, t) for t in office_text(data, r"word/document\.xml")]
    elif ext == ".pdf":
        from pypdf import PdfReader
        parts = [(f"{name}, page {n}", p.extract_text() or "") for n, p in enumerate(PdfReader(io.BytesIO(data)).pages, 1)]
    else:
        parts = [(f"{name}, {t.splitlines()[0].strip('# ')}" if t.startswith("#") else name, t)
                 for t in re.split(r"\n(?=#+ )", data.decode("utf-8", "replace")) if t.strip()]
    return [{"id": f"{name}#{n}", "source": "File", "title": t, "text": x} for n, (t, x) in enumerate(parts, 1) if x.strip()]


def read_folder(folder):
    """Documents and CSV tables of a folder. A CSV with the columns of one of the four tables counts as that table."""
    docs, tables, extra, errors = [], {}, {}, []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        path, ext = os.path.join(folder, name), os.path.splitext(name)[1].lower()
        try:
            if ext in DOC_TYPES:
                docs += read_file(name, open(path, "rb").read())
            elif ext == ".csv":
                df = pd.read_csv(path)
                kind = next((k for k, cols in evidence.COLUMNS.items() if set(cols) <= set(df.columns)), None)
                (tables if kind else extra).setdefault(kind or re.sub(r"\W+", "_", name[:-4].lower()).strip("_"), []).append(df)
        except Exception as e:  # one broken file must not hide the others
            errors.append(f"{name}: {e}")
    return docs, tables, extra, errors
