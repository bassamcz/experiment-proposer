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
