"""Deep web search.

Runs on Anthropic's server-side `web_search` and `web_fetch` tools, so there is
no second search API key to buy and no scraper to maintain. "Deep" means the
model fans a question out into several queries, reads across the results, and
returns structured findings with sources -- not one query and one page.

Every result goes through the disk cache, so re-running a plan costs nothing.
"""
from __future__ import annotations

from typing import Any

from . import cache, llm

WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search"}
WEB_FETCH = {"type": "web_fetch_20260209", "name": "web_fetch"}
TOOLS = [WEB_SEARCH, WEB_FETCH]

_SYSTEM = """You are a research agent. You search the web, read what you find, and \
report only what the sources actually say.

Rules:
- Search broadly first, then fetch the specific pages that matter. Several \
narrow queries beat one broad one.
- Every claim carries the URL it came from. If you cannot source it, leave the \
field empty rather than guessing.
- Never invent a name, an email address, a job title, or a salary. An empty \
field is a correct answer; a plausible fabrication is not.
- Return only the JSON the schema asks for."""


def research(
    question: str,
    schema: dict,
    *,
    context: str = "",
    model: str = "claude-sonnet-5",
    effort: str = "medium",
    max_tokens: int = 12000,
    ttl: float = 21600.0,
) -> Any:
    """Ask a question of the live web and get structured JSON back.

    `schema` is a JSON Schema; the reply is guaranteed to match it.
    """
    prompt = question if not context else f"{question}\n\nContext you already have:\n{context}"
    reply = llm.ask(
        prompt,
        system=_SYSTEM,
        model=model,
        effort=effort,
        max_tokens=max_tokens,
        schema=schema,
        tools=TOOLS,
        ttl=ttl,
    )
    return reply.json()


def fetch(url: str, want: str = "the main content", ttl: float = 604800.0) -> str:
    """Read one page and return its substance as text. Cached for a week."""
    return cache.memo(
        "fetch",
        {"url": url, "want": want},
        lambda: llm.ask(
            f"Fetch {url} and return {want} as plain text. No commentary, no summary "
            f"of your own -- just the content. If the page cannot be read, return "
            f"exactly: UNREADABLE",
            model="claude-sonnet-5",
            effort="low",
            max_tokens=8000,
            tools=[WEB_FETCH],
            cacheable=False,
        ).text,
        ttl=ttl,
    )


LIST_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "source": {"type": "string"},
                },
                "required": ["text", "source"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["findings"],
    "additionalProperties": False,
}


def facts(question: str, **kw: Any) -> list[dict[str, str]]:
    """Convenience wrapper: a sourced list of findings for an open question."""
    return research(question, LIST_SCHEMA, **kw).get("findings", [])
