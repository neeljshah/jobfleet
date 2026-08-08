"""Agent mode: Claude Code is the runtime, this module is its hands.

The normal path has Python calling the Anthropic API, which needs an API key.
Agent mode inverts that. Claude Code -- already authenticated, already able to
search the web and read pages -- does the thinking, and calls these verbs to do
the parts an agent cannot do from a chat turn: drive Chrome, fill a form, upload
a file, write to the database.

Every verb takes and returns JSON on stdout, so an agent can drive the whole
loop through Bash with no API key anywhere in the system.

    jobfleet agent status                      what is set up, what to do next
    jobfleet agent add-jobs   < jobs.json      record what you found by searching
    jobfleet agent queue                       what to apply to next
    jobfleet agent posting --job ID            the URL and what we know
    jobfleet agent fields  --job ID            open the form, list its controls
    jobfleet agent fill    --job ID < map.json fill it, upload, screenshot
    jobfleet agent submit  --job ID            press the button (explicit, separate)
    jobfleet agent contact --job ID < c.json   record a person you found
    jobfleet agent draft   --job ID < msg.json file an email draft
    jobfleet agent send    --draft ID          send it, if the profile allows

The split between `fill` and `submit` is deliberate: an agent should look at the
screenshot before pressing anything.
"""
from __future__ import annotations

import json
import sys
from typing import Any

from . import ats, config, db, resume as resume_mod

# One browser context reused across verbs in a single agent session, so the
# agent can call fields -> fill -> submit without three cold Chrome starts.
_ctx = None
_pages: dict[str, Any] = {}


def out(payload: Any) -> int:
    print(json.dumps(payload, indent=1, default=str))
    return 0


def stdin_json() -> Any:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    return json.loads(raw)


def _browser(p: config.Profile):
    global _ctx
    from . import apply

    if _ctx is None:
        _ctx = apply.browser(p)
    return _ctx


def _page(p: config.Profile, job) -> Any:
    from . import apply

    jid = job["id"]
    if jid not in _pages:
        page = _browser(p).new_page()
        page.goto(db.field(job, "url"), wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        apply._open_form(page)
        _pages[jid] = page
    return _pages[jid]


def close() -> None:
    global _ctx
    if _ctx is not None:
        from . import apply

        apply.close(_ctx)
        _ctx = None
        _pages.clear()


# --------------------------------------------------------------------------


def status(p: config.Profile) -> int:
    from . import board, outreach

    thin = [n for n, v in (("titles", p.titles), ("keywords", p.keywords),
                           ("story", p.story), ("answers", p.answers),
                           ("boards", p.boards)) if not v]
    counts = {
        "jobs_known": db.rows("SELECT COUNT(*) n FROM jobs")[0]["n"],
        "unapplied": len(db.unapplied(p.name, limit=999)),
        "applied_today": db.applied_today(p.name),
        "drafted_today": db.drafted_today(p.name),
        "filled_awaiting_you": db.rows(
            "SELECT COUNT(*) n FROM applications WHERE profile=? AND status='filled'",
            (p.name,))[0]["n"],
    }
    return out({
        "profile": {
            "name": p.name, "industry": p.industry, "titles": p.titles,
            "locations": p.locations, "seniority": p.seniority,
            "boards": p.boards, "auto_submit": p.auto_submit,
            "auto_send": bool(p.raw.get("auto_send", False)),
            "resume_chars": len(p.resume_text),
            "resume_looks_garbled": config.looks_garbled(p.resume_text),
            "answers_known": sorted(p.answers),
            "missing_from_profile": thin,
        },
        "counts": counts,
        "caps": {"apply_per_day": p.daily_apply_cap, "draft_per_day": p.daily_draft_cap},
        "halted": config.stopped(),
        "gmail_ready": outreach.gmail_ready(),
        "board": board.summary(),
        "story": p.story,
        "evidence": p.evidence,
    })


def add_jobs(p: config.Profile, payload: Any) -> int:
    """Record postings the agent found by searching. Scores are the agent's."""
    jobs = payload if isinstance(payload, list) else payload.get("jobs", [])
    saved = []
    for j in jobs:
        if not j.get("url") or not j.get("company") or not j.get("title"):
            continue
        j.setdefault("source", "claude_code")
        jid = db.save_job(j, found_by=p.name)
        if j.get("score") is not None:
            db.score_job(jid, float(j["score"]), j.get("reason", ""))
        saved.append({"id": jid, "company": j["company"], "title": j["title"]})
    db.log("agent_add_jobs", p.name, count=len(saved))
    return out({"saved": len(saved), "jobs": saved})


def queue(p: config.Profile, limit: int, min_score: float) -> int:
    rows = db.unapplied(p.name, limit=limit, min_score=min_score)
    return out({"count": len(rows), "jobs": [
        {"id": r["id"], "company": r["company"], "title": r["title"],
         "location": r["location"], "url": r["url"], "score": r["score"],
         "reason": r["reason"]}
        for r in rows
    ]})


def posting(p: config.Profile, job_id: str) -> int:
    rows = db.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not rows:
        return out({"error": f"no job {job_id}"})
    r = rows[0]
    return out({"id": r["id"], "company": r["company"], "title": r["title"],
                "location": r["location"], "url": r["url"], "score": r["score"],
                "description": r["description"] or "",
                "hint": "fetch the url yourself for the full posting text"})


def save_resume(p: config.Profile, job_id: str, path: str, variant: str) -> int:
    """Record a resume the agent tailored and wrote to disk, plus its ATS score."""
    from pathlib import Path

    src = Path(path)
    if not src.exists():
        return out({"error": f"no file at {path}"})
    text = src.read_text(encoding="utf-8", errors="replace") if src.suffix == ".txt" else ""
    job = db.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
    report = {}
    if text and job:
        report = ats.coverage(text, db.field(job[0], "description") or text)
    final = resume_mod.as_pdf(str(src)) if src.suffix == ".txt" else str(src)
    db.record_application(job_id, p.name, "queued", variant=variant, resume_path=final)
    db.log("agent_resume", p.name, job_id, variant=variant, path=final,
           ats=report.get("score"))
    return out({"resume": final, "ats": report})


def fields(p: config.Profile, job_id: str) -> int:
    """Open the posting in Chrome and return every form control on it."""
    from . import apply

    job = db.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not job:
        return out({"error": f"no job {job_id}"})
    page = _page(p, job[0])
    found = page.evaluate(apply._SCRAPE)
    known = {f["ref"]: p.answers and None for f in found}  # placeholder for shape
    return out({
        "url": page.url,
        "count": len(found),
        "fields": found,
        "your_answers": p.answers,
        "hint": "return {ref: value} for what you can answer honestly. Omit a ref "
                "to leave it blank. A blank REQUIRED field blocks submit, which is "
                "correct -- never invent work authorization or salary.",
        "_": known and None,
    })


def fill(p: config.Profile, job_id: str, mapping: dict[str, str], resume_path: str) -> int:
    """Type the agent's answers into the real form, upload, screenshot."""
    from . import apply

    job = db.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not job:
        return out({"error": f"no job {job_id}"})
    job = job[0]
    page = _page(p, job)
    scraped = {f["ref"]: f for f in page.evaluate(apply._SCRAPE)}

    filled, failed, unanswered = 0, [], []
    for ref, value in (mapping or {}).items():
        field = scraped.get(ref)
        if not field or value in (None, ""):
            continue
        loc = page.locator(f'[data-jf="{ref}"]')
        try:
            if field["tag"] == "select":
                loc.select_option(label=value, timeout=4000)
            elif field["type"] in ("checkbox", "radio"):
                if str(value).strip().lower() in ("yes", "true", "1", "on", "checked"):
                    loc.check(timeout=4000)
            else:
                loc.fill(str(value), timeout=4000)
            filled += 1
        except Exception as exc:
            failed.append({"ref": ref, "error": str(exc)[:200]})

    for ref, field in scraped.items():
        if field.get("required") and not mapping.get(ref) and not field.get("value"):
            unanswered.append(field["label"])

    resume_path = resume_path or (db.rows(
        "SELECT resume_path FROM applications WHERE job_id=? AND profile=?",
        (job_id, p.name)) or [{"resume_path": ""}])[0]["resume_path"]
    uploaded = apply._upload(page, resume_path) if resume_path else 0

    shots = config.home() / "screenshots" / p.name
    shots.mkdir(parents=True, exist_ok=True)
    shot = shots / f"{job_id}-filled.png"
    page.screenshot(path=str(shot), full_page=True)

    status_ = "filled"
    db.record_application(job_id, p.name, status_, screenshot=str(shot),
                          resume_path=resume_path,
                          detail=f"agent filled {filled}")
    # Persist the mapping. Each CLI call is its own process, so the browser does
    # not survive to the next verb -- `submit` reopens the page and replays this.
    db.log("agent_fill", p.name, job_id, filled=filled, uploaded=uploaded,
           mapping=mapping, resume_path=resume_path)
    return out({
        "status": status_, "filled": filled, "uploaded": uploaded,
        "failed": failed, "unanswered_required": unanswered,
        "screenshot": str(shot),
        "can_submit": not unanswered,
        "hint": "look at the screenshot before submitting" if not unanswered
                else "do NOT submit: required questions are unanswered",
    })


def _last_fill(p: config.Profile, job_id: str) -> dict[str, Any]:
    rows = db.rows(
        "SELECT payload FROM events WHERE kind='agent_fill' AND job_id=? AND profile=? "
        "ORDER BY id DESC LIMIT 1", (job_id, p.name))
    return json.loads(rows[0]["payload"]) if rows else {}


def submit(p: config.Profile, job_id: str) -> int:
    from . import apply

    job = db.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not job:
        return out({"error": f"no job {job_id}"})

    page = _pages.get(job_id)
    if page is None:
        # Separate process from the `fill` call. Reopen and replay the saved
        # mapping rather than submitting a form that is now empty.
        prior = _last_fill(p, job_id)
        if not prior.get("mapping"):
            return out({"error": "no recorded fill for this job -- run `agent fill` first"})
        page = _page(p, job[0])
        scraped_now = {f["ref"]: f for f in page.evaluate(apply._SCRAPE)}
        replayed = 0
        for ref, value in prior["mapping"].items():
            field = scraped_now.get(ref)
            if not field or not value:
                continue
            try:
                loc = page.locator(f'[data-jf="{ref}"]')
                if field["tag"] == "select":
                    loc.select_option(label=str(value), timeout=4000)
                elif field["type"] in ("checkbox", "radio"):
                    if str(value).strip().lower() in ("yes", "true", "1", "on", "checked"):
                        loc.check(timeout=4000)
                else:
                    loc.fill(str(value), timeout=4000)
                replayed += 1
            except Exception:
                continue
        if prior.get("resume_path"):
            apply._upload(page, prior["resume_path"])
        if replayed < len([v for v in prior["mapping"].values() if v]):
            db.log("agent_replay_partial", p.name, job_id, replayed=replayed)

    scraped = page.evaluate(apply._SCRAPE)
    blocking = [f["label"] for f in scraped if f.get("required") and not f.get("value")]
    if blocking:
        return out({"status": "blocked", "unanswered_required": blocking,
                    "note": "refusing to submit with unanswered required fields"})

    ok = apply._submit(page)
    page.wait_for_timeout(2500)
    shots = config.home() / "screenshots" / p.name
    shot = shots / f"{job_id}-submitted.png"
    page.screenshot(path=str(shot), full_page=True)
    db.record_application(job_id, p.name, "submitted" if ok else "filled",
                          screenshot=str(shot),
                          detail="submitted by agent" if ok else "no submit button found")
    db.log("agent_submit", p.name, job_id, ok=ok)
    return out({"status": "submitted" if ok else "filled", "screenshot": str(shot)})


def contact(p: config.Profile, job_id: str, payload: dict) -> int:
    payload = dict(payload)
    payload["job_id"] = job_id
    if not payload.get("email"):
        return out({"error": "no email -- record nothing rather than a guess"})
    cid = db.save_contact(payload)
    db.log("agent_contact", p.name, job_id, name=payload.get("name"))
    return out({"contact_id": cid, "email": payload["email"],
                "confidence": payload.get("email_confidence", 0)})


def draft(p: config.Profile, job_id: str, payload: dict) -> int:
    from . import outreach

    if db.drafted_today(p.name) >= p.daily_draft_cap:
        return out({"status": "capped", "cap": p.daily_draft_cap})
    who = {"id": payload.get("contact_id"), "name": payload.get("to_name", ""),
           "email": payload.get("to_email", ""), "company": payload.get("company", "")}
    if not who["email"]:
        return out({"error": "no recipient email"})
    msg = {"subject": payload.get("subject", ""),
           "body": outreach._sign(payload.get("body", ""), p),
           "variant": payload.get("variant", "agent")}
    location = outreach._to_gmail(p, who, msg) or outreach._to_file(p, who, msg)
    did = db.save_draft({"contact_id": who["id"], "job_id": job_id, "profile": p.name,
                         "subject": msg["subject"], "body": msg["body"],
                         "variant": msg["variant"], "location": location})
    db.log("agent_draft", p.name, job_id, to=who["email"], location=location)
    return out({"draft_id": did, "location": location, "to": who["email"],
                "subject": msg["subject"]})


def send(p: config.Profile, draft_id: int) -> int:
    from . import outreach

    rows = db.rows("SELECT * FROM drafts WHERE id=?", (draft_id,))
    if not rows:
        return out({"error": f"no draft {draft_id}"})
    result = outreach.send_draft(p, rows[0])
    return out(result)
