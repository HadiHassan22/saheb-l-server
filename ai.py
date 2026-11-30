"""Every AI call the bot makes, all through one OpenRouter key.

- The first check is TypeSafe's Jev, on OpenRouter's Decisions API. It is
  pinned to one version because the thresholds were tuned on it.
- The second look, and Saheb's reply to a flagged message, are Claude
  Haiku: rare, and they shape what the admins are told.
- Chat is CHAT, DeepSeek V4.1 Flash: it answers far more often, and
  writes the server's Libanezy best of the models compared
  (chat_eval.py). It can do only what assistant.py's code allows.

Every call's cost is what OpenRouter says it billed; the listed prices are
only a fallback. Every call goes only to providers with zero data
retention, so nothing members write is kept or trained on.

The server owner sets the key and a monthly budget with /ai-key; paying for
the AI is part of keeping the bot online. The key is stored in a file only
the bot's own user can read. OPENROUTER_API_KEY in the environment is used
when no key has been set, for running the bot locally.
"""

import base64
import json
import os
import time
from dataclasses import dataclass, field

import aiohttp

import store

FIRST_CHECK = "typesafe/jev-1.13"
REVIEWER = "anthropic/claude-haiku-4.5"
CHAT = "deepseek/deepseek-v4.1-flash"
BASE = "https://openrouter.ai/api/v1"
DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"
DEFAULT_BUDGET = 10.0
TIMEOUT = aiohttp.ClientTimeout(total=90)
# Dollars per million tokens (in, out), used only when OpenRouter doesn't
# say what a call cost.
PRICES = {REVIEWER: (1.00, 5.00), CHAT: (0.15, 0.60)}


class Unavailable(Exception):
    """No key, or this month's budget is spent. The AI pauses; AutoMod's
    own blocks keep working."""


class ProviderError(Exception):
    """OpenRouter refused or failed. `.code` is the HTTP status."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# ---------- the key and the budget ----------

def _secrets():
    return store.load("ai", {})


def key():
    return _secrets().get("key") or os.environ.get("OPENROUTER_API_KEY", "")


def configure(new_key, budget):
    saved = _secrets()
    saved.update(key=new_key.strip(), budget=float(budget))
    store.save("ai", saved, private=True)


def _month(now):
    return time.strftime("%Y-%m", time.gmtime(now))


def spending(now):
    """(spent, budget) in dollars for the current month."""
    saved = _secrets()
    spent = saved.get("spent", {}).get(_month(now), 0.0)
    return spent, saved.get("budget", DEFAULT_BUDGET)


def _spend(amount, now):
    saved = _secrets()
    month = _month(now)
    saved["spent"] = {month: saved.get("spent", {}).get(month, 0.0) + amount}
    store.save("ai", saved, private=True)


def _ready(now):
    if not key():
        raise Unavailable("no AI key has been set")
    spent, budget = spending(now)
    if spent >= budget:
        raise Unavailable(f"this month's AI budget (${budget:.2f}) is spent")


def _bill(model, usage, now):
    billed = usage.get("cost")
    if billed is None:
        price_in, price_out = PRICES.get(model, PRICES[REVIEWER])
        billed = ((usage.get("prompt_tokens") or 0) * price_in
                  + (usage.get("completion_tokens") or 0) * price_out) / 1_000_000
    _spend(float(billed), now)


# ---------- the wire ----------

def _terse(body):
    """An API error body, shortened to something a log line can hold."""
    try:
        error = json.loads(body).get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error)[:200]
        return str(error or body)[:200]
    except (json.JSONDecodeError, AttributeError):
        return (body or "")[:200]


def _loads(text):
    try:
        return json.loads(text or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}


async def _post(url, payload, api_key=None):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        async with session.post(
            url, json=payload,
            headers={"Authorization": f"Bearer {api_key or key()}",
                     "Content-Type": "application/json",
                     "X-Title": "Saheb l Server"},
        ) as response:
            body = await response.text()
            if response.status >= 400:
                raise ProviderError(_terse(body), code=response.status)
    return _loads(body)


def _extra(model):
    """What every chat request adds: the real cost back, only providers
    with zero data retention, and no reasoning. Reasoning shares the
    reply's max_tokens, and a reasoning turn can spend all of it and answer
    nothing. Claude answers without thinking when the field is left out."""
    extra = {"usage": {"include": True},
             "provider": {"zdr": True, "data_collection": "deny"}}
    if not model.startswith("anthropic/"):
        extra["reasoning"] = {"enabled": False}
    return extra


def _closed(schema):
    """`schema` with every object closed to extra fields, as a strict
    structured output needs."""
    if isinstance(schema, dict):
        closed = {k: _closed(v) for k, v in schema.items()}
        if closed.get("type") == "object":
            closed["additionalProperties"] = False
        return closed
    if isinstance(schema, list):
        return [_closed(item) for item in schema]
    return schema


# ---------- the first check and the second look ----------

async def first_check(state, questions, api_key=None):
    """Jev's answers, as {question: answer}."""
    now = time.time()
    if api_key is None:
        _ready(now)
    data = await _post(DECISIONS_URL, {"model": FIRST_CHECK, "state": state,
                                       "questions": questions}, api_key)
    if api_key is None:
        _spend(float((data.get("usage") or {}).get("cost") or 0.0), now)
    return data.get("answers") or {}


async def review(prompt, schema, max_tokens=400):
    """Haiku's structured answer to `prompt`, as a dict."""
    now = time.time()
    _ready(now)
    data = await _post(f"{BASE}/chat/completions", {
        "model": REVIEWER,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "answer", "strict": True, "schema": _closed(schema)}},
        **_extra(REVIEWER)})
    _bill(REVIEWER, data.get("usage") or {}, now)
    choices = data.get("choices") or []
    return _loads((choices[0].get("message") or {}).get("content") if choices else "")


async def check_key(candidate):
    """Raise ProviderError if `candidate` cannot reach the first check.
    Costs a fraction of a cent."""
    await first_check("Hello", {"greeting": {
        "type": "noul", "instructions": "Is this a greeting?"}}, api_key=candidate)


# ---------- chat ----------

@dataclass
class Call:
    name: str
    args: dict
    id: str = ""


@dataclass
class Reply:
    text: str = ""
    calls: list = field(default_factory=list)
    raw: object = None   # the model's own turn, replayed as it was sent


def said(text, images=None):
    """A member's turn. `images` is a list of (mime type, raw bytes) the
    model sees alongside the text."""
    return {"role": "user", "text": text, "images": images or []}


def answered(reply):
    return {"role": "model", "text": reply.text, "raw": reply.raw}


def returned(results):
    """Tool results: [{"id", "result"}]."""
    return {"role": "tool", "results": results}


def _messages(system, turns):
    messages = [{"role": "system", "content": system}]
    for turn in turns:
        if turn["role"] == "user":
            content = turn["text"]
            if turn.get("images"):
                content = [{"type": "text", "text": turn["text"]}] + [
                    {"type": "image_url", "image_url": {
                        "url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}
                    for mime, data in turn["images"]]
            messages.append({"role": "user", "content": content})
        elif turn["role"] == "model":
            # Replayed verbatim: a turn rebuilt from its text loses its
            # tool calls, and the results after it would answer nothing.
            messages.append(turn.get("raw") or {"role": "assistant",
                                                "content": turn.get("text") or ""})
        else:
            messages += [{"role": "tool", "tool_call_id": r["id"], "content": r["result"]}
                         for r in turn["results"]]
    return messages


async def converse(system, turns, tools, max_tokens=600, model=None):
    """One turn of conversation with tools, through CHAT (or `model`,
    which chat_eval.py passes to compare others)."""
    now = time.time()
    _ready(now)
    model = model or CHAT
    payload = {"model": model, "messages": _messages(system, turns),
               "max_tokens": max_tokens, "temperature": 0.7, **_extra(model)}
    if tools:
        payload["tools"] = [{"type": "function", "function": tool} for tool in tools]
    data = await _post(f"{BASE}/chat/completions", payload)
    usage = data.get("usage") or {}
    _bill(model, usage, now)
    choices = data.get("choices") or []
    if not choices:
        return Reply()
    message = choices[0].get("message") or {}
    return Reply(
        text=(message.get("content") or "").strip(), raw=message,
        calls=[Call(name=(call.get("function") or {}).get("name", ""),
                    args=_loads((call.get("function") or {}).get("arguments")),
                    id=call.get("id", ""))
               for call in message.get("tool_calls") or []])
