"""The Claude layer: model routing, prompt caching, disk caching, token accounting.

Three things save real money here, in order of size:
  1. Model routing -- classification runs on Haiku, not Opus (`Profile.model_for`).
  2. Prompt caching -- the stable system block carries a cache breakpoint, so a
     long shared preamble is billed at ~0.1x on every request after the first.
  3. Disk caching -- an identical request inside the TTL never leaves the machine.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import cache, config

if TYPE_CHECKING:  # pragma: no cover
    import anthropic

# Prompt caching needs a minimum prefix or it silently does nothing.
# Values are per model, in tokens; ~4 chars/token is close enough to gate on.
_CACHE_MIN_TOKENS = {
    "claude-opus-5": 512,
    "claude-fable-5": 512,
    "claude-opus-4-8": 1024,
    "claude-sonnet-5": 1024,
    "claude-sonnet-4-6": 1024,
    "claude-haiku-4-5": 4096,
}
# Models that accept adaptive thinking + output_config.effort.
_ADAPTIVE = {
    "claude-opus-5",
    "claude-fable-5",
    "claude-opus-4-8",
    "claude-opus-4-7",
    "claude-sonnet-5",
    "claude-sonnet-4-6",
}
# $ per million tokens (input, output), for the local spend meter only.
_PRICE = {
    "claude-opus-5": (5.0, 25.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-4-5": (1.0, 5.0),
}

_client: anthropic.Anthropic | None = None
_lock = threading.RLock()


def client() -> "anthropic.Anthropic":
    """The SDK is imported here, not at module scope, so agent mode works with
    the SDK absent. Agent mode is the no-API-key path; making every command
    depend on the API client would make that claim false."""
    global _client
    import anthropic

    with _lock:
        if _client is None:
            # Resolves ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, or an `ant auth login`
            # profile -- in that order. Don't hardcode a key.
            # max_retries covers 429/5xx with exponential backoff, which matters
            # once several workers are calling at once.
            _client = anthropic.Anthropic(max_retries=4)
    return _client


@dataclass
class Usage:
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cached_locally: bool = False

    @property
    def dollars(self) -> float:
        inp, out = _PRICE.get(self.model, (3.0, 15.0))
        billed_in = self.input_tokens + self.cache_write * 1.25 + self.cache_read * 0.1
        return (billed_in * inp + self.output_tokens * out) / 1_000_000


@dataclass
class Reply:
    text: str
    usage: Usage
    raw: Any = None

    def json(self) -> Any:
        """Parse the reply as JSON.

        With `schema=` the API guarantees this parses. Without it -- or after the
        structured-output fallback below -- the model may wrap JSON in a fence or
        a sentence, so unwrap those before giving up.
        """
        t = self.text.strip()
        if t.startswith("```"):
            t = t.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            return json.loads(t)
        except json.JSONDecodeError:
            start, end = t.find("{"), t.rfind("}")
            if start == -1 or end <= start:
                raise
            return json.loads(t[start : end + 1])


_spend: list[Usage] = []
# Hard ceiling for one process. Nobody should discover the cost of a runaway
# loop on their statement. Override with JOBFLEET_MAX_SPEND=5.00, or 0 for none.
_budget = float(os.environ.get("JOBFLEET_MAX_SPEND", "10.0"))


class BudgetExceeded(RuntimeError):
    """Raised when this run has spent its ceiling. Not an error in the code --
    a guardrail doing its job."""


def set_budget(dollars: float) -> None:
    global _budget
    _budget = dollars


def spent() -> float:
    with _lock:
        return sum(u.dollars for u in _spend if not u.cached_locally)


def _charge(u: Usage) -> None:
    with _lock:
        _spend.append(u)


def check_budget() -> None:
    if _budget and spent() >= _budget:
        raise BudgetExceeded(
            f"this run has spent about ${spent():.2f}, at the ${_budget:.2f} ceiling. "
            f"Raise it with JOBFLEET_MAX_SPEND, or run `jobfleet stats` to see where it went."
        )


def spend_report() -> dict[str, Any]:
    with _lock:
        live = [u for u in _spend if not u.cached_locally]
        cached = sum(1 for u in _spend if u.cached_locally)
        calls = len(_spend)
    return {
        "calls": calls,
        "served_from_disk_cache": cached,
        "cache_hit_rate": round(cached / calls, 3) if calls else 0.0,
        "input_tokens": sum(u.input_tokens for u in live),
        "output_tokens": sum(u.output_tokens for u in live),
        "cache_read_tokens": sum(u.cache_read for u in live),
        "estimated_usd": round(sum(u.dollars for u in live), 4),
        "budget_usd": _budget,
    }


def ask(
    prompt: str,
    *,
    system: str = "",
    model: str = "claude-sonnet-5",
    effort: str = "medium",
    max_tokens: int = 8000,
    schema: dict | None = None,
    tools: list[dict] | None = None,
    ttl: float = 86400.0,
    cacheable: bool = True,
) -> Reply:
    """One Claude call with every optimization applied.

    `schema` turns on structured outputs, so `.json()` is guaranteed to parse.
    `tools` takes server-side tool definitions (web search/fetch) -- those run on
    Anthropic's side, so there is no tool loop to write here.
    """
    config.check_stop()
    req = _build(prompt, system, model, effort, max_tokens, schema, tools)

    # Cache lookup happens before the budget check on purpose: a cached answer
    # costs nothing, so being at the ceiling should not block it.
    if cacheable:
        k = cache.key("llm", req)
        hit = cache.get(k)
        if hit is not None:
            u = Usage(model=model, cached_locally=True)
            _charge(u)
            return Reply(text=hit, usage=u)

    import anthropic

    check_budget()
    try:
        resp = client().messages.create(**req)
    except anthropic.BadRequestError as exc:
        # Structured outputs and the citations that web search returns can
        # conflict. Rather than fail the whole run, ask for the same shape in
        # the prompt and parse it -- Reply.json() handles fenced or wrapped JSON.
        if not (schema and tools):
            raise
        db_log = f"structured output rejected with tools, retrying in-prompt: {exc}"[:300]
        _note(db_log)
        fallback = _build(
            f"{prompt}\n\nReturn ONLY a JSON object matching this schema, with no "
            f"prose and no code fence:\n{json.dumps(schema)}",
            system, model, effort, max_tokens, None, tools,
        )
        resp = client().messages.create(**fallback)

    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model declined this request ({getattr(resp, 'stop_details', None)})")

    text = "".join(b.text for b in resp.content if b.type == "text")
    u = Usage(
        model=model,
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
        cache_read=getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
        cache_write=getattr(resp.usage, "cache_creation_input_tokens", 0) or 0,
    )
    _charge(u)
    if cacheable and text:
        cache.put(cache.key("llm", req), text, ttl)
    return Reply(text=text, usage=u, raw=resp)


def _build(prompt, system, model, effort, max_tokens, schema, tools) -> dict:
    req: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        block: dict[str, Any] = {"type": "text", "text": system}
        # Only mark a breakpoint when the prefix can actually clear the minimum.
        if len(system) >= _CACHE_MIN_TOKENS.get(model, 1024) * 4:
            block["cache_control"] = {"type": "ephemeral"}
        req["system"] = [block]

    out: dict[str, Any] = {}
    if model in _ADAPTIVE:
        req["thinking"] = {"type": "adaptive"}
        out["effort"] = effort
    if schema:
        out["format"] = {"type": "json_schema", "schema": schema}
    if out:
        req["output_config"] = out
    if tools:
        req["tools"] = tools
    return req


def _note(message: str) -> None:
    from . import db

    db.log("llm_note", note=message)


def count(text: str, model: str = "claude-sonnet-5") -> int:
    """Real token count from the API. Never estimate with tiktoken -- it is
    OpenAI's tokenizer and is wrong for Claude by 15-20% on prose, more on code."""
    return cache.memo(
        "count",
        {"m": model, "t": text},
        lambda: client()
        .messages.count_tokens(model=model, messages=[{"role": "user", "content": text}])
        .input_tokens,
        ttl=86400 * 30,
    )


# No text is under 2 chars/token, so anything shorter than this cannot exceed
# the budget and needs no API call to prove it.
_CHARS_PER_TOKEN_FLOOR = 2


def trim(text: str, max_tokens: int, model: str = "claude-sonnet-5") -> str:
    """Cut oversized context down, checking a real token count only when it matters.

    `count()` is a network round trip, and trim is called on nearly every resume,
    email, and form answer. Most of those are obviously short, so the cheap
    character bound settles them without touching the API; only genuinely
    borderline text pays for an exact count.

    Truncation is a last resort -- prefer sending less in the first place.
    """
    if len(text) <= max_tokens * _CHARS_PER_TOKEN_FLOOR:
        return text
    try:
        if count(text, model) <= max_tokens:
            return text
    except Exception:
        pass  # counting is an optimization; never let it fail the caller
    budget = max_tokens * 4
    head, tail = int(budget * 0.7), int(budget * 0.3)
    return f"{text[:head]}\n\n[... {len(text) - head - tail} characters trimmed ...]\n\n{text[-tail:]}"


def have_credentials() -> bool:
    """An unset ANTHROPIC_API_KEY does not mean there are no credentials --
    an `ant auth login` profile on disk works too."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists() or (
        Path(os.environ.get("APPDATA", "")) / "Anthropic"
    ).exists()
