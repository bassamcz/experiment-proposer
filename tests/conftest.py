import json
import os
import re
import shutil
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pretend_keychain(items):
    """Answers like the Mac's `security` tool, from a dict."""
    def run(*a, stdin=None):
        if a[0] == "-i":
            name, value = re.search(r'-a (\S+) -w "(.*)"', stdin).groups()
            items[name] = value
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        name = a[a.index("-a") + 1]
        got = items.pop(name, None) if a[0] == "delete-generic-password" else items.get(name)
        return types.SimpleNamespace(returncode=0 if got else 44, stdout=(got or "") if "-w" in a else "", stderr="")
    run.items = items
    return run


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own .proposer folder with a finished setup (a simulated shop, the sample files, a tested AI) and no real AI.
    The related tests come from the saved eval replies. `fresh` takes all of it away again."""
    import agent
    import app
    import brain
    import llm
    import sources
    monkeypatch.setattr(brain, "HOME", str(tmp_path / "home"))
    monkeypatch.setattr(brain, "LOCAL", str(tmp_path / "none.yaml"))
    (tmp_path / "none.yaml").write_text(json.dumps({"data_dir": "worlds/holdout-101", "documents_dir": os.path.join(brain.HERE, "samples"), "ai": "anthropic", "ai_tested": "anthropic",
                                                    "sources": {"database": {"target": "samples/database"}}}))
    (tmp_path / "home").mkdir()
    shutil.copy(os.path.join(brain.HERE, "results", "llm_cache.json"), tmp_path / "home")
    agent.remember("anthropic")
    brain.write_json(brain.home("goal.json"), {"metric": "orders a week", "now": 1771, "target": 2400, "by": "2027-06-30", "per_order": 1, "note": ""})
    monkeypatch.setattr(sources, "security", pretend_keychain({}))  # never the real one
    monkeypatch.setattr(sources.sys, "platform", "darwin")
    monkeypatch.setattr(agent.shutil, "which", lambda n: None)
    monkeypatch.setattr(app, "run_soon", lambda: None)
    monkeypatch.setitem(app.NOW, "stamp", None)
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k in ("CACHE", "BUDGETS", "PROVIDER", "MODEL"):
        monkeypatch.setattr(llm, k, getattr(llm, k))
    return tmp_path


@pytest.fixture
def fresh(home):
    """The very first start: nothing connected."""
    shutil.rmtree(home / "home")
    (home / "none.yaml").unlink()
    return home
