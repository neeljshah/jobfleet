"""Answering the arbitrary questions application forms ask.

Two tiers, cheapest first:
  1. Canned answers from the profile, matched by keyword. Free, instant, and
     covers the majority of fields (name, email, work authorization, notice).
  2. Claude, for anything left -- the essay boxes and the odd screener.

Anything the profile does not support comes back empty rather than invented.
The form filler treats an empty required answer as a reason to stop, which is
the correct outcome: a wrong answer to "are you legally authorized to work"
is worse than an unfinished application.
"""
from __future__ import annotations

import re
from typing import Any

from . import config, llm

# Fields we can always answer from the profile, no model call needed.
_DIRECT = [
    (r"first\s*name", lambda p: p.name.split()[0] if p.name else ""),
    (r"last\s*name|surname|family name", lambda p: " ".join(p.name.split()[1:])),
    (r"full\s*name|^name$|your name", lambda p: p.name),
    (r"e-?mail", lambda p: p.email),
    (r"phone|mobile|telephone", lambda p: p.phone),
    (r"linked\s*in", lambda p: p.links.get("linkedin", "")),
    (r"git\s*hub", lambda p: p.links.get("github", "")),
    (r"portfolio|website|personal site", lambda p: p.links.get("website", "")),
    (r"city|location|where are you based", lambda p: p.location),
]

_SYSTEM = """You answer job application questions as the candidate, in first person.

Rules:
- Use only what the candidate's profile and resume support. Never invent an \
employer, a number, a credential, or a preference the profile does not state.
- Match the length the field expects: a one-line box gets one line, a "tell us \
about a time" box gets 100-150 words.
- Plain, direct, specific. No throat-clearing ("I am thrilled to..."), no \
buzzwords, no em dashes.
- If the profile genuinely does not support an answer, return exactly: UNKNOWN
- Return the answer text only."""


def canned(p: config.Profile, question: str) -> str:
    q = question.lower().strip()
    for key, value in p.answers.items():
        if key.lower() in q:
            return str(value)
    for pattern, get in _DIRECT:
        if re.search(pattern, q):
            return get(p) or ""
    return ""


def answer(p: config.Profile, question: str, *, job: Any = None, description: str = "") -> str:
    """Answer one question. Empty string means 'we don't know' -- never a guess."""
    direct = canned(p, question)
    if direct:
        return direct

    config.check_stop()
    where = f"{job['title']} at {job['company']}" if job is not None else "this role"
    prompt = (
        f"Application question: {question}\n\n"
        f"Role: {where}\n"
        f"Posting: {llm.trim(description, 1200)}\n\n"
        f"Candidate profile:\n"
        f"  name: {p.name}\n  location: {p.location}\n"
        f"  links: {p.links}\n"
        f"  background: {llm.trim(p.background, 1500)}\n"
        f"  known answers: {p.answers}\n\n"
        f"Resume:\n{llm.trim(p.resume_text, 2000)}"
    )
    text = llm.ask(
        prompt, system=_SYSTEM, model=p.model_for("write"), effort=p.effort, max_tokens=1200
    ).text.strip()
    return "" if text.upper().startswith("UNKNOWN") else text


def answer_all(p: config.Profile, questions: list[str], **kw: Any) -> dict[str, str]:
    return {q: answer(p, q, **kw) for q in questions}
