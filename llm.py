"""LLM estimator: one call per weekly run reads the evidence pack and judges every backlog idea.

Every reply is saved in results/llm_cache.json under a hash of (model, prompt), so the eval re-runs
offline with no API key. LIVE=1 calls the API for prompts not in the cache.
The prompt was frozen in the same commit as the worlds, before any estimator was tuned.
"""
import hashlib
import http.client
import json
import os
import re
import subprocess
import types
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "results", "llm_cache.json")
PROVIDER = os.environ.get("PROVIDER", "deepseek")
MODEL = os.environ.get("MODEL") or {"deepseek": "deepseek-flash"}.get(PROVIDER, "claude-sonnet-5-5")
# $ per million tokens (input, output), for the spend guard. Read from the providers' price pages on 2026-12-19.
# OpenAI input is its cache write price and DeepSeek its peak price: the highest a normal call can cost.
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "gpt-6.2-sol": (2.5, 10.0), "gemini-helium": (1.5, 7.5), "deepseek-flash": (0.3, 1.2),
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


# The API providers. People pick a provider, the app picks the model: this is the one place it is set (`models` in proposer.yaml changes it).
NAMES = {"anthropic": "Claude", "openai": "OpenAI", "gemini": "Gemini", "deepseek": "DeepSeek"}
MODELS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-6.2-sol", "gemini": "gemini-helium", "deepseek": "deepseek-flash"}
# Fixed on purpose: a key typed for one provider must never follow ANTHROPIC_BASE_URL or OPENAI_BASE_URL to another host.
URLS = {"anthropic": "https://api.anthropic.com", "openai": "https://api.openai.com", "gemini": "https://generativelanguage.googleapis.com", "deepseek": "https://api.deepseek.com/anthropic"}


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
    """One API call in the shape of Anthropic's Messages API, whoever answers. A failure becomes one plain sentence with the real reason, and never holds the key."""
    if provider in ("openai", "gemini"):
        try:
            return (_openai if provider == "openai" else _gemini)(key, **k)
        except (KeyError, TypeError, IndexError):
            raise RuntimeError(f"{NAMES[provider]} sent an answer this app cannot read. Try again.") from None
    import anthropic
    k |= {"thinking": {"type": "disabled"}} if provider == "deepseek" else {"output_config": {"effort": "low"}}  # DeepSeek's thinking once ran past 8000 tokens with no answer
    try:
        return _client(provider, key).messages.create(**k)
    except anthropic.APIConnectionError as e:
        raise RuntimeError(reason(provider, "timeout" if isinstance(e, anthropic.APITimeoutError) else "offline")) from None
    except anthropic.AnthropicError as e:
        raise RuntimeError(reason(provider, getattr(e, "status_code", None), getattr(e, "body", None) or str(e), key)) from None


def _post(provider, key, path, body):
    """OpenAI and Gemini over plain HTTP. A redirect is an error, because it could carry the key to another host."""
    import sources
    req = urllib.request.Request(URLS[provider] + path, json.dumps(body).encode(), {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(sources._NoRedirect).open(req, timeout=240) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            said = json.loads(text)
        except ValueError:
            said = text
        raise RuntimeError(reason(provider, e.code, said, key)) from None
    except ValueError:
        raise RuntimeError(f"{NAMES[provider]} sent an answer this app cannot read. Try again.") from None
    except (OSError, http.client.HTTPException) as e:
        raise RuntimeError(reason(provider, "timeout" if isinstance(getattr(e, "reason", e), TimeoutError) else "offline")) from None


class Turn(list):
    """The blocks of one answer, plus what the provider sent, which has to go back unchanged in the next call."""
    raw = None


def _reply(blocks, raw, used, cut):
    content = Turn(types.SimpleNamespace(**b) for b in blocks)
    content.raw = raw
    return types.SimpleNamespace(content=content, usage=types.SimpleNamespace(input_tokens=used[0], output_tokens=used[1]), stop_reason="max_tokens" if cut else "end_turn")


def _tool_use(id, name, arguments):
    try:
        args = json.loads(arguments or "{}")
    except ValueError:
        args = {}  # the tool then says what is missing, and the model tries again
    return {"type": "tool_use", "id": id, "name": name, "input": args if isinstance(args, dict) else {}}


def _openai(key, model, max_tokens, messages, system="", tools=()):
    """The Responses API: OpenAI's newer models take no tools over Chat Completions unless reasoning is off, and this one cannot turn it off."""
    items = []
    for m in messages:
        c = m["content"]
        items += [{"role": m["role"], "content": c}] if isinstance(c, str) else c.raw if m["role"] == "assistant" else [{"type": "function_call_output", "call_id": r["tool_use_id"], "output": r["content"]} for r in c]
    r = _post("openai", key, "/v1/responses", {"model": model, "input": items, "store": False, "max_output_tokens": max_tokens, "reasoning": {"effort": "low"}}
              | ({"instructions": system} if system else {})
              | ({"tools": [{"type": "function", "name": t["name"], "description": t["description"], "parameters": t["input_schema"], "strict": False} for t in tools]} if tools else {}))
    blocks = []
    for i in r["output"]:
        if i["type"] == "message":
            blocks += [{"type": "text", "text": c["text"]} for c in i["content"] if c["type"] == "output_text"]
        elif i["type"] == "function_call":
            blocks.append(_tool_use(i["call_id"], i["name"], i["arguments"]))
    return _reply(blocks, r["output"], (r["usage"]["input_tokens"], r["usage"]["output_tokens"]), r.get("status") == "incomplete")


def _gemini(key, model, max_tokens, messages, system="", tools=()):
    """Gemini through its OpenAI-compatible Chat Completions. Its answer carries a thought signature that has to come back."""
    talk = [{"role": "system", "content": system}] if system else []
    for m in messages:
        c = m["content"]
        talk += [{"role": m["role"], "content": c}] if isinstance(c, str) else [c.raw] if m["role"] == "assistant" else [{"role": "tool", "tool_call_id": r["tool_use_id"], "content": r["content"]} for r in c]
    r = _post("gemini", key, "/v1beta/openai/chat/completions", {"model": model, "messages": talk, "max_completion_tokens": max_tokens, "reasoning_effort": "low"}
              | ({"tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]} if tools else {}))
    msg, u = r["choices"][0]["message"], r["usage"]
    blocks = ([{"type": "text", "text": msg["content"]}] if msg.get("content") else []) + [_tool_use(c["id"], c["function"]["name"], c["function"]["arguments"]) for c in msg.get("tool_calls") or []]
    # total minus prompt, so thinking tokens are counted as output like the bill does
    return _reply(blocks, msg, (u["prompt_tokens"], max(u["completion_tokens"], u.get("total_tokens", 0) - u["prompt_tokens"])), r["choices"][0].get("finish_reason") == "length")


def reason(provider, code, body=None, key=None):
    name = NAMES[provider]
    if code == "timeout":
        return f"{name} took too long to answer. Try again."
    if code == "offline":
        return f"{name} could not be reached. Is this computer online?"
    body = body[0] if isinstance(body, list) and body else body  # Gemini wraps its error in a list
    inner = body.get("error", body) if isinstance(body, dict) else body
    kind = str(inner.get("code")) if isinstance(inner, dict) else ""
    said = " ".join(str(inner.get("message") if isinstance(inner, dict) and inner.get("message") else inner).split())
    said = (said.replace(key, "[key]") if key else said)[:200]  # scrub first: a cut could leave half a key
    if code == 401 or code == 400 and re.search(r"valid api key|api key not valid", said, re.I):  # Gemini answers 400 to a wrong key
        return f"{name} refused this key ({code}). Copy it again, or make a new one."
    if code == 402 or kind in ("insufficient_quota", "credit_balance_exhausted") or code != 429 and re.search(r"credit|balance|billing", said, re.I):
        return f"This {name} account has no credit to use. Add some on its billing page. {name} said: {said}"
    if code == 429:
        return f"{name} says this key has reached a limit (429). It said: {said}"
    if code and code >= 500:
        return f"{name} has a problem right now ({code}). Try again later."
    return f"{name} said{f' ({code})' if code else ''}: {said}"


def cost(model, used):
    """Dollars for [input tokens, output tokens], at PRICES."""
    pin, pout = PRICES.get(model, (10.0, 50.0))  # an unknown model counts as an expensive one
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
    msg = send(provider, key, model=model, max_tokens=16000, messages=[{"role": "user", "content": p}])
    text = "" if msg.stop_reason == "max_tokens" else "".join(b.text for b in msg.content if b.type == "text")  # half a list would look like a finished one
    return text, [msg.usage.input_tokens, msg.usage.output_tokens]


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
