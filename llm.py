"""LLM estimator: one call per weekly run reads the evidence pack and judges every backlog idea.

Every reply is saved in results/llm_cache.json under a hash of (model, prompt), so the eval re-runs
offline with no API key. LIVE=1 calls the API for prompts not in the cache.
The prompt was frozen in the same commit as the worlds, before any estimator was tuned.
"""
import hashlib
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "results", "llm_cache.json")
PROVIDER = os.environ.get("PROVIDER", "deepseek")
MODEL = os.environ.get("MODEL") or {"deepseek": "deepseek-flash"}.get(PROVIDER, "claude-sonnet-5-5")
# $ per million tokens (input, output), for the spend guard. DeepSeek is an upper bound, not its list price.
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "deepseek-flash": (1.0, 4.0),
          "claude-code": (0.0, 0.0), "own-agent": (0.0, 0.0)}  # your own plan, no API bill
BUDGETS = {"claude-sonnet-5-5": 0.60, "deepseek-flash": 0.30, "claude-code": 1.0, "own-agent": 1.0}  # eval, per model; the app sets its own (app.py)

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


# Fixed on purpose: a key typed for one provider must never follow ANTHROPIC_BASE_URL to another host.
URLS = {"anthropic": "https://api.anthropic.com", "deepseek": "https://api.deepseek.com/anthropic"}
NAMES = {"anthropic": "Anthropic", "deepseek": "DeepSeek"}


def _cache():
    return json.load(open(CACHE)) if os.path.exists(CACHE) else {}


def _key(prompt):
    return hashlib.sha256(f"{MODEL}\n{prompt}".encode()).hexdigest()[:16]


def _client(provider, key=None):
    """The app always passes its own key. Without one (only LIVE=1 eval runs) it comes from the environment or the author's Keychain."""
    import anthropic
    env, item = {"deepseek": ("DEEPSEEK_API_KEY", "Deepseek")}.get(provider, ("ANTHROPIC_API_KEY", "anthropic"))
    key = key or os.environ.get(env) or subprocess.run(["security", "find-generic-password", "-s", item, "-w"], capture_output=True, text=True).stdout.strip()
    return anthropic.Anthropic(api_key=key, base_url=URLS[provider], timeout=240, max_retries=1)


def send(provider, key=None, **k):
    """One API call. A failure becomes one plain sentence with the real reason, and never holds the key."""
    import anthropic
    try:
        return _client(provider, key).messages.create(**k)
    except anthropic.AnthropicError as e:
        raise RuntimeError(reason(e, provider, key)) from None


def reason(e, provider, key=None):
    import anthropic
    name, code, body = NAMES[provider], getattr(e, "status_code", None), getattr(e, "body", None)
    inner = body.get("error", body) if isinstance(body, dict) else body
    said = " ".join(str(inner.get("message") if isinstance(inner, dict) and inner.get("message") else e).split())
    said = (said.replace(key, "[key]") if key else said)[:200]  # scrub first: a cut could leave half a key
    if isinstance(e, anthropic.APITimeoutError):
        return f"{name} took too long to answer. Try again."
    if isinstance(e, anthropic.APIConnectionError):
        return f"{name} could not be reached. Is this computer online?"
    if code == 401:
        return f"{name} refused this key (401). Copy it again, or make a new one."
    if code == 402 or re.search(r"credit|balance|billing", said, re.I):
        return f"This {name} account has no credit to use. Add some on its billing page. {name} said: {said}"
    if code == 429:
        return f"{name} says this key has reached a limit (429). It said: {said}"
    if code and code >= 500:
        return f"{name} has a problem right now ({code}). Try again later."
    return f"{name} said{f' ({code})' if code else ''}: {said}"


def cost(model, used):
    """Dollars for [input tokens, output tokens], at PRICES."""
    pin, pout = PRICES.get(model, (5.0, 25.0))
    return (used[0] * pin + used[1] * pout) / 1e6


def spent(model=None):
    """Dollars used by cached replies of one model, at PRICES."""
    model = model or MODEL
    return sum(cost(model, v["usage"]) for v in _cache().values() if v["model"] == model)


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


def fetch(p, provider, model, key=None):
    """The slow part: one call, (text, [input tokens, output tokens]). Reads no module settings, so it can run without a lock."""
    if provider == "claude-code":
        import agent
        return agent.ask_claude_code(p), [0, 0]
    # DeepSeek without thinking (in Watchdog, thinking ran past 8000 tokens with no answer); Sonnet adaptive, low effort
    extra = {"thinking": {"type": "disabled"}} if provider == "deepseek" else {"output_config": {"effort": "low"}}
    msg = send(provider, key, model=model, max_tokens=16000, messages=[{"role": "user", "content": p}], **extra)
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
