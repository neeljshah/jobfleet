"""Find jobs, then score them against one person's profile.

Discovery is deliberately search-driven rather than scraper-driven: job boards
change their markup constantly and block scrapers, while the same postings are
indexed and readable. Fewer moving parts, nothing to keep patched.
"""
from __future__ import annotations

import time
from typing import Any

from . import config, db, llm, pool, search

JOBS_SCHEMA = {
    "type": "object",
    "properties": {
        "jobs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "company": {"type": "string"},
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "location": {"type": "string"},
                    "salary": {"type": "string"},
                    "posted": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["company", "title", "url", "location", "salary", "posted", "summary"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["jobs"],
    "additionalProperties": False,
}

SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "score": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["url", "score", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["scores"],
    "additionalProperties": False,
}


def _queries(p: config.Profile) -> list[str]:
    """Build search queries for whatever field this person is actually in.

    Nothing here assumes software. A nurse's profile produces nursing queries and
    a nurse's job boards; the only inputs are their own titles, keywords, and
    industry. `boards:` lets a profile name the places its field actually posts
    (Idealist, Mediabistro, a state licensing board), since every industry has
    its own and no generic list would cover them.
    """
    where = p.locations or (["remote"] if p.remote_ok else [])
    industry = f" {p.industry}" if p.industry else ""
    out: list[str] = []

    for title in p.titles or ([p.industry] if p.industry else ["jobs"]):
        for loc in where or [""]:
            out.append(f"{title}{industry} {loc} jobs posted this week".strip())
    for kw in p.keywords[:4]:
        out.append(f"{kw} {p.seniority}{industry} openings hiring now".strip())
    for board in p.boards[:4]:
        title = (p.titles or [p.industry or "jobs"])[0]
        out.append(f"{title} openings on {board}".strip())
    return out[:14]


def find(p: config.Profile, *, limit: int = 40, freshness_hours: int = 12) -> list[dict[str, Any]]:
    """Search the live web for openings matching the profile.

    Queries run in parallel -- they are independent, and searching twelve ways
    one at a time is most of what used to make a cycle slow.
    """
    queries = _queries(p)

    def one(q: str) -> list[dict[str, Any]]:
        return search.research(
            f"Find currently open job postings for: {q}.\n"
            f"Only include postings you can link directly to an application page "
            f"(company careers site, Greenhouse, Lever, Ashby, Workday, or the "
            f"board's own posting page). Skip aggregator landing pages, expired "
            f"postings, and anything you cannot confirm is still open.\n"
            f"Return up to 15 postings.",
            JOBS_SCHEMA,
            model=p.model_for("read"),
            effort="medium",
            ttl=freshness_hours * 3600,
        ).get("jobs", [])

    found: dict[str, dict[str, Any]] = {}
    for batch in pool.kept(pool.par_map(one, queries, label="discover")):
        for j in batch:
            if not j.get("url") or _excluded(j, p):
                continue
            j["source"] = "web_search"
            found[db.fingerprint(j["company"], j["title"], j["url"])] = j

    jobs = list(found.values())[:limit]
    db.log("discover", p.name, queries=len(queries), found=len(jobs))
    return jobs


def _excluded(job: dict[str, Any], p: config.Profile) -> bool:
    blob = f"{job.get('company','')} {job.get('title','')} {job.get('summary','')}".lower()
    return any(term.lower() in blob for term in p.exclude)


def score(p: config.Profile, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rate each job 0-1 against the profile. Runs on the cheap model in one batch."""
    if not jobs:
        return []
    listing = "\n".join(
        f"- url: {j['url']}\n  {j.get('title','')} at {j.get('company','')} "
        f"({j.get('location','')}, {j.get('salary','') or 'salary not listed'})\n"
        f"  {j.get('summary','')[:300]}"
        for j in jobs
    )
    system = (
        "You score job postings against one candidate's profile. Return a score "
        "from 0 to 1 for each posting and a one-sentence reason.\n"
        "1.0 = clearly worth applying today. 0.5 = plausible but a stretch. "
        "0.0 = wrong field, wrong level, or explicitly excluded.\n"
        "Score every url you are given, exactly once."
    )
    prompt = (
        f"Candidate:\n"
        f"  titles wanted: {', '.join(p.titles) or 'unspecified'}\n"
        f"  seniority: {p.seniority or 'unspecified'}\n"
        f"  locations: {', '.join(p.locations) or 'any'} (remote ok: {p.remote_ok})\n"
        f"  minimum salary: {p.min_salary or 'unspecified'}\n"
        f"  keywords: {', '.join(p.keywords)}\n"
        f"  avoid: {', '.join(p.exclude)}\n"
        f"  background: {llm.trim(p.background or p.resume_text, 1500)}\n\n"
        f"Postings:\n{listing}"
    )
    result = llm.ask(
        prompt, system=system, model=p.model_for("sort"), max_tokens=4000, schema=SCORE_SCHEMA
    ).json()
    by_url = {s["url"]: s for s in result.get("scores", [])}
    for j in jobs:
        s = by_url.get(j["url"], {})
        j["score"] = float(s.get("score", 0))
        j["reason"] = s.get("reason", "")
    return sorted(jobs, key=lambda j: j["score"], reverse=True)


def sweep(p: config.Profile, *, limit: int = 40) -> list[dict[str, Any]]:
    """Find, score, and store. Returns what was stored, best first."""
    jobs = score(p, find(p, limit=limit))
    for j in jobs:
        j["id"] = db.save_job(j, found_by=p.name)
        db.score_job(j["id"], j["score"], j["reason"])
    db.log("sweep", p.name, stored=len(jobs), at=time.time())
    return jobs


def describe(job: dict[str, Any] | Any) -> str:
    """Full posting text, fetched and cached. Needed for tailoring and answers."""
    url = db.field(job, "url")
    if not url:
        return ""
    text = search.fetch(url, "the full job description, requirements, and how to apply")
    return "" if text.strip() == "UNREADABLE" else text
