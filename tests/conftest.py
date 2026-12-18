import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own empty .proposer folder, no local settings and no real AI."""
    import agent
    import app
    import brain
    import llm
    monkeypatch.setattr(brain, "HOME", str(tmp_path / "home"))
    monkeypatch.setattr(brain, "LOCAL", str(tmp_path / "none.yaml"))
    monkeypatch.setattr(agent.shutil, "which", lambda n: None)
    monkeypatch.setattr(app, "run_soon", lambda: None)
    monkeypatch.setitem(app.NOW, "stamp", None)
    for k in ("ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k in ("CACHE", "BUDGETS", "PROVIDER", "MODEL"):
        monkeypatch.setattr(llm, k, getattr(llm, k))
    return tmp_path
