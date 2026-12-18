"""LLM estimator: one call per weekly run reads the evidence pack and judges every backlog idea.

Every reply is saved in results/llm_cache.json under a hash of (model, prompt), so the eval re-runs
offline with no API key. LIVE=1 calls the API for prompts not in the cache.
The prompt was frozen in the same commit as the worlds, before any estimator was tuned.
"""
import hashlib
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "results", "llm_cache.json")
PROVIDER = os.environ.get("PROVIDER", "deepseek")
MODEL = os.environ.get("MODEL") or {"deepseek": "deepseek-flash"}.get(PROVIDER, "claude-sonnet-5-5")
# $ per million tokens (input, output), for the spend guard. DeepSeek is an upper bound, not its list price.
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "deepseek-flash": (1.0, 4.0),
          "claude-code": (0.0, 0.0)}  # your own Claude Code plan, no API bill
BUDGETS = {"claude-sonnet-5-5": 0.60, "deepseek-flash": 0.30, "claude-code": 1.0}  # eval, per model; the app sets its own (app.py)

PROMPT = """You help an online clothing shop pick its next A/B tests. Below is everything the shop has
measured: past experiments with their observed lift on purchase conversion, the release log, the reach of
each surface, and a backlog of untested ideas.

For every backlog idea, judge from THIS shop's history only. Effects differ from shop to shop, so do not
rely on what usually works elsewhere. Ideas that pull the same lever (the same mechanism, such as social
proof, urgency or checkout friction, even when worded differently or placed on another page) tend to move
conversion the same way here.

For each idea return:
- related: ids of past experiments that test the same mechanism (can be empty)
- duplicate_of: the id of a past experiment that already tested this same change in other words, else ""
- shipped: true if the release log shows this same change is already live, else false
- lift_low, lift_mid, lift_high: your 80% range and best guess for its relative lift on purchase
  conversion if tested on its surface and segment, as decimals (0.03 means +3%)
- why: one short sentence

Reply with a JSON array only, one object per backlog idea, in backlog order:
[{{"id": "I01", "related": ["E04"], "duplicate_of": "", "shipped": false, "lift_low": -0.01, "lift_mid": 0.02, "lift_high": 0.05, "why": "..."}}]

{pack}"""


def _cache():
    return json.load(open(CACHE)) if os.path.exists(CACHE) else {}


def _key(prompt):
    return hashlib.sha256(f"{MODEL}\n{prompt}".encode()).hexdigest()[:16]


def _client(provider=None):
    import anthropic
    if (provider or PROVIDER) == "deepseek":
        key = os.environ.get("DEEPSEEK_API_KEY") or subprocess.run(
            ["security", "find-generic-password", "-s", "Deepseek", "-w"], capture_output=True, text=True).stdout.strip()
        return anthropic.Anthropic(api_key=key, base_url="https://api.deepseek.com/anthropic")
    key = os.environ.get("ANTHROPIC_API_KEY") or subprocess.run(
        ["security", "find-generic-password", "-s", "anthropic", "-w"], capture_output=True, text=True).stdout.strip()
    return anthropic.Anthropic(api_key=key)


def spent(model=None):
    """Dollars used by cached replies of one model, at PRICES."""
    model = model or MODEL
    pin, pout = PRICES[model]
    return sum(v["usage"][0] * pin + v["usage"][1] * pout for v in _cache().values() if v["model"] == model) / 1e6


def prompt(pack):
    return PROMPT.format(pack=pack)


def judge(pack, live=os.environ.get("LIVE") == "1"):
    """Parsed list of per-idea judgements, or None when the prompt is not cached and LIVE is off."""
    p = prompt(pack)
    cache, key = _cache(), _key(p)
    if key not in cache:
        if not live:
            return None
        check_budget()
        return _parse(_save(key, *fetch(p, PROVIDER, MODEL)))
    return _parse(cache[key]["text"])


def check_budget():
    if spent() > BUDGETS[MODEL]:
        raise RuntimeError(f"spend guard: {MODEL} has used ${spent():.3f}, budget ${BUDGETS[MODEL]}")


def fetch(p, provider, model):
    """The slow part: one call, (text, [input tokens, output tokens]). Reads no module settings, so it can run without a lock."""
    if provider == "claude-code":
        import agent
        return agent.ask_claude_code(p), [0, 0]
    # DeepSeek without thinking (in Watchdog, thinking ran past 8000 tokens with no answer); Sonnet adaptive, low effort
    extra = {"thinking": {"type": "disabled"}} if provider == "deepseek" else {"output_config": {"effort": "low"}}
    msg = _client(provider).messages.create(model=model, max_tokens=16000, messages=[{"role": "user", "content": p}], **extra)
    return "".join(b.text for b in msg.content if b.type == "text"), [msg.usage.input_tokens, msg.usage.output_tokens]


def _save(key, text, usage):
    cache = _cache()  # re-read: another process may have written
    cache[key] = {"model": MODEL, "text": text, "usage": usage}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w"), indent=1)
    return text


def _parse(text):
    try:  # a reply that is not JSON counts as no answer for every idea, not as a crash
        return json.loads(text[text.index("["):text.rindex("]") + 1])
    except ValueError:
        return []
