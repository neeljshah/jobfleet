"""Evidence beyond the resume.

A resume is a summary someone wrote months ago. The proof is usually elsewhere:
repositories, a portfolio, published work, a licence registry, a personal site.
This module reads those and writes a short evidence brief that every later
prompt can draw on -- so a tailored resume can cite the project that actually
demonstrates the skill, and a cold email can open on something real.

Deliberately not software-only. GitHub gets a dedicated reader because its API
is public and structured; everything else is read as a web page, which works
just as well for a design portfolio, a publication list, or a clinic bio.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from . import cache, config, llm, pool, search

GITHUB_USER = re.compile(r"github\.com/([A-Za-z0-9-]+)/?$", re.I)
_UA = {"User-Agent": "jobfleet (github.com/neeljshah/jobfleet)"}


def _api(url: str) -> Any:
    """Unauthenticated GitHub API read. 60 requests/hour is plenty for a profile."""
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def github(url_or_user: str, top: int = 8) -> dict[str, Any]:
    """Real projects, languages, and descriptions from a public GitHub profile."""
    match = GITHUB_USER.search(url_or_user)
    user = match.group(1) if match else url_or_user.strip().strip("/")

    def fetch() -> dict[str, Any]:
        try:
            profile = _api(f"https://api.github.com/users/{user}")
            repos = _api(f"https://api.github.com/users/{user}/repos?per_page=100&sort=pushed")
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as exc:
            return {"error": str(exc), "user": user}

        owned = [r for r in repos if not r.get("fork")]
        owned.sort(key=lambda r: (r.get("stargazers_count", 0), r.get("pushed_at", "")), reverse=True)
        languages: dict[str, int] = {}
        for r in owned:
            if r.get("language"):
                languages[r["language"]] = languages.get(r["language"], 0) + 1
        return {
            "user": user,
            "name": profile.get("name") or "",
            "bio": profile.get("bio") or "",
            "public_repos": profile.get("public_repos", 0),
            "followers": profile.get("followers", 0),
            "languages": sorted(languages, key=languages.get, reverse=True)[:8],
            "projects": [
                {
                    "name": r["name"],
                    "description": (r.get("description") or "")[:200],
                    "language": r.get("language") or "",
                    "stars": r.get("stargazers_count", 0),
                    "url": r.get("html_url", ""),
                    "updated": (r.get("pushed_at") or "")[:10],
                }
                for r in owned[:top]
            ],
        }

    return cache.memo("github", {"u": user, "n": top}, fetch, ttl=86400 * 3)


def page(url: str) -> str:
    """Any other source: portfolio, publications, personal site, registry entry."""
    return search.fetch(url, "the substantive content: projects, work, credentials, publications")


def gather(p: config.Profile) -> dict[str, Any]:
    """Read every source in the profile, in parallel."""
    urls = list(p.sources)
    for link in p.links.values():
        if link and link not in urls:
            urls.append(link)

    def read(url: str) -> tuple[str, Any]:
        config.check_stop()
        if GITHUB_USER.search(url):
            return url, github(url)
        return url, page(url)

    return {url: data for url, data in pool.kept(pool.par_map(read, urls, label="sources"))}


_SYSTEM = """You write a short evidence brief about one person, from sources they \
published themselves.

- Only what the sources actually show. No inference about seniority, no praise, \
no adjectives about the person.
- Prefer specifics that a hiring manager would find checkable: a named project \
and what it does, a technology or method actually used, a publication, a \
credential, a measurable result the source states.
- Group into short lines. No headings, no bullets-within-bullets, no preamble.
- 150 words maximum. If the sources are thin, write less. Never pad.
- If a source contradicts the resume, say so plainly in one line at the end.
- No em dashes."""


def brief(p: config.Profile, sources: dict[str, Any] | None = None) -> str:
    """Turn raw sources into the evidence paragraph the profile carries."""
    sources = sources if sources is not None else gather(p)
    if not sources:
        return ""
    blob = json.dumps(sources, indent=1, default=str)
    return llm.ask(
        f"Person: {p.name}, {p.industry or 'unspecified field'}\n"
        f"Their resume says:\n{llm.trim(p.resume_text, 1500)}\n\n"
        f"Their published sources:\n{llm.trim(blob, 6000)}",
        system=_SYSTEM,
        model=p.model_for("read"),
        effort="medium",
        max_tokens=1200,
    ).text.strip()


def write_back(p: config.Profile, text: str) -> str:
    """Save the brief into the person's profile YAML, preserving everything else."""
    import yaml

    path = config.profiles_dir() / f"{p.raw.get('_file', p.name)}.yaml"
    if not path.exists():
        candidates = [q for q in config.profiles_dir().glob("*.yaml")
                      if (yaml.safe_load(q.read_text(encoding="utf-8")) or {}).get("name") == p.name]
        if not candidates:
            return ""
        path = candidates[0]
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data["evidence"] = text
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False),
        encoding="utf-8",
    )
    return str(path)
