import json

import app
import evidence
import page
import proposer


def briefs():
    w = evidence.load("worlds/holdout-101")
    return proposer.briefs(w, proposer.judge_rules(w))


def test_page_keeps_evidence_apart_and_escapes_data():
    bs = briefs()
    bs[0] = dict(bs[0], title="<script>x</script>")
    html = page.render(bs, {bs[0]["id"]: {"status": "approved", "at": "now"}}, {"source": "s", "judge": "rules", "run_at": "t", "port": 1})
    assert "Evidence, measured" in html and "Estimate, a guess" in html and ">Approved<" in html
    assert "<script>x</script>" not in html and "\u2014" not in html and "\u2013" not in html


def test_prompt_labels_the_estimate_and_asks_for_approval():
    p = page.ai_prompt(briefs()[0])
    assert "Estimate (a guess" in p and "Nothing runs until I approve" in p


def test_decisions_are_saved_and_served(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "STATE", str(tmp_path / "d.json"))
    monkeypatch.setattr(app, "LOCAL", str(tmp_path / "none.yaml"))
    app.run()
    first = app.NOW["briefs"][0]["id"]
    json.dump({first: {"status": "rejected", "at": "x"}}, open(app.STATE, "w"))
    out = app.briefs_json()
    assert out[0]["decision"]["status"] == "rejected" and out[1]["decision"]["status"] == "waiting"


def test_llm_on_your_own_data_caches_outside_the_repo(tmp_path, monkeypatch):
    import shutil
    import types

    import llm
    shutil.copytree("worlds/holdout-101", tmp_path / "mine")
    reply = json.dumps([{"id": "I01", "related": ["E02"], "duplicate_of": "", "shipped": False,
                         "lift_low": 0.0, "lift_mid": 0.02, "lift_high": 0.04, "why": "a \u2014 b"}])
    fake = types.SimpleNamespace(messages=types.SimpleNamespace(create=lambda **k: types.SimpleNamespace(
        content=[types.SimpleNamespace(type="text", text=reply)], usage=types.SimpleNamespace(input_tokens=10, output_tokens=10))))
    monkeypatch.setattr(llm, "_client", lambda: fake)
    monkeypatch.setattr(llm, "CACHE", llm.CACHE)
    monkeypatch.setattr(llm, "BUDGETS", llm.BUDGETS)
    monkeypatch.setattr(app, "HERE", app.HERE)
    monkeypatch.setattr(app, "STATE", str(tmp_path / "d.json"))
    local = tmp_path / "local.yaml"
    local.write_text(f"data_dir: {tmp_path / 'mine'}\njudge: llm\nprovider: anthropic\nmodel: claude-sonnet-5-5\n")
    monkeypatch.setattr(app, "LOCAL", str(local))
    before = open("results/llm_cache.json").read()
    cache = app.os.path.join(app.HERE, ".proposer", "llm_cache.json")
    had = app.os.path.exists(cache) and open(cache).read()
    try:
        app.run()
        assert not app.NOW["error"], app.NOW["error"]
        assert llm.CACHE == cache and open("results/llm_cache.json").read() == before
        assert "\u2014" not in json.dumps([b["estimate"]["why"] for b in app.NOW["briefs"]], ensure_ascii=False)
    finally:
        if had is False:
            app.os.remove(cache)
        else:
            open(cache, "w").write(had)
