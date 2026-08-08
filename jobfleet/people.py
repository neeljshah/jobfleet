"""Find the specific person to contact at a company, and their email.

Two steps, kept separate because they fail differently:
  1. Identify the human -- hiring manager, recruiter, or the team lead who owns
     the req. This is public research: the model searches and reads.
  2. Resolve their email. Only two ways count as an answer here: the address
     appears verbatim in a public source, or the company's pattern is confirmed
     from at least two other addresses at that domain and applied to this name.

A guessed address with no evidence is returned with confidence 0 and is never
drafted to. Bouncing cold email into a spam trap is how a sending domain dies.
"""
from __future__ import annotations

import re
from typing import Any

from . import config, db, llm, search

PEOPLE_SCHEMA = {
    "type": "object",
    "properties": {
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "role": {"type": "string"},
                    "why_them": {"type": "string"},
                    "linkedin": {"type": "string"},
                    "source": {"type": "string"},
                },
                "required": ["name", "role", "why_them", "linkedin", "source"],
                "additionalProperties": False,
            },
        },
        "email_domain": {"type": "string"},
    },
    "required": ["people", "email_domain"],
    "additionalProperties": False,
}

EMAIL_SCHEMA = {
    "type": "object",
    "properties": {
        "email": {"type": "string"},
        "confidence": {"type": "number"},
        "basis": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["email", "confidence", "basis", "evidence"],
    "additionalProperties": False,
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)


def find_people(p: config.Profile, job: Any, limit: int = 3) -> list[dict[str, Any]]:
    """Identify who to contact about a specific role."""
    config.check_stop()
    question = (
        f"Who at {job['company']} would own hiring for this role: "
        f"{job['title']} ({job['location']})?\n\n"
        f"Look for, in order of preference: the hiring manager or team lead the "
        f"role reports to, a recruiter who has posted about this team, then the "
        f"head of the function.\n"
        f"Only name people you can point to a public source for -- the company "
        f"site, the job posting itself, a conference bio, a public profile, a "
        f"press mention. If you cannot confirm someone exists in that role right "
        f"now, do not list them.\n"
        f"Also return the company's email domain (e.g. 'acme.com') if you can "
        f"confirm it. Return at most {limit} people."
    )
    result = search.research(
        question, PEOPLE_SCHEMA, model=p.model_for("read"), effort="high", ttl=604800
    )
    people = result.get("people", [])[:limit]
    for person in people:
        person["company"] = job["company"]
        person["email_domain"] = result.get("email_domain", "")
    return people


def resolve_email(p: config.Profile, person: dict[str, Any]) -> dict[str, Any]:
    """Find or derive the person's email, with an honest confidence score."""
    config.check_stop()
    question = (
        f"Find the work email address for {person['name']}, {person.get('role','')} "
        f"at {person['company']}.\n\n"
        f"Two acceptable answers:\n"
        f"  (a) The address appears verbatim in a public source. confidence 0.9-1.0, "
        f"basis 'published'.\n"
        f"  (b) You confirmed the company's address pattern from at least TWO other "
        f"real addresses at {person.get('email_domain') or 'the company domain'}, and "
        f"applied that pattern to this person's name. confidence 0.5-0.75, basis 'pattern'.\n\n"
        f"If neither holds, return an empty email with confidence 0 and basis 'unknown'. "
        f"Do not guess a pattern from a single example, and never invent evidence. "
        f"List the URL of every source you used."
    )
    result = search.research(
        question, EMAIL_SCHEMA, model=p.model_for("read"), effort="high", ttl=2592000
    )
    email = (result.get("email") or "").strip()
    if not _EMAIL_RE.match(email):
        result["email"], result["confidence"] = "", 0.0
    if result.get("basis") == "pattern" and len(result.get("evidence", [])) < 2:
        # Claimed a pattern without showing the work. Downgrade, don't discard.
        result["confidence"] = min(float(result.get("confidence", 0)), 0.35)
    return result


def prospect(p: config.Profile, job: Any, min_confidence: float = 0.5) -> list[dict[str, Any]]:
    """Full pipeline for one job: find people, resolve emails, store the keepers."""
    kept = []
    for person in find_people(p, job):
        found = resolve_email(p, person)
        contact = {
            "job_id": job["id"],
            "company": job["company"],
            "name": person["name"],
            "role": person.get("role", ""),
            "linkedin": person.get("linkedin", ""),
            "email": found["email"],
            "email_confidence": float(found.get("confidence", 0)),
            "evidence": found.get("evidence", []),
            "why_them": person.get("why_them", ""),
        }
        if contact["email"] and contact["email_confidence"] >= min_confidence:
            contact["id"] = db.save_contact(contact)
            kept.append(contact)
        else:
            db.log("contact_dropped", p.name, job["id"], name=person["name"],
                   confidence=contact["email_confidence"], basis=found.get("basis"))
    db.log("prospect", p.name, job["id"], kept=len(kept))
    return kept
