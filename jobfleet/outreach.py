"""Cold outreach -- drafted, never sent.

Every message lands in the sender's Gmail drafts (or as an .eml file they can
open in any mail client). A human reads it and presses send.

This is deliberate. Auto-sending cold mail at volume is how a personal domain
ends up in spam filters within a week, and one bad generated paragraph reaches
a real hiring manager with your friend's name on it. Drafting keeps the whole
research and writing pipeline automatic and puts one second of human judgment
at the only step that is hard to undo.
"""
from __future__ import annotations

import base64
import re
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from . import analytics, config, db, llm

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]

_SYSTEM = """You write one short cold email from a job seeker to a specific person \
at a company they want to work for.

What works:
- 90 to 130 words. Four short paragraphs at most.
- Open with why THIS person and THIS company, using something concrete from the \
research provided. Never "I hope this finds you well" or "I came across your company".
- One specific, verifiable thing the candidate has done that maps to what the \
role needs. A real number if the resume has one.
- Close with a small, easy ask. A short call, or a pointer to the right person.
- Plain sentences. No em dashes, no buzzwords, no bullet lists, no signature \
block (the mail client adds it).

What fails: flattery, life story, listing every skill, "I would be a great fit", \
anything the resume does not support.

Return exactly two lines:
SUBJECT: <subject line, under 60 characters, lowercase-ish, no clickbait>
BODY:
<the email>"""


def compose(p: config.Profile, contact: dict[str, Any], job: Any, description: str = "") -> dict[str, str]:
    """Write one email. Returns {subject, body, variant}."""
    config.check_stop()
    variant = analytics.pick_variant("email", p.name)
    angle = analytics.VARIANTS["email"][variant]

    prompt = (
        f"Recipient: {contact['name']}, {contact.get('role','')} at {contact['company']}\n"
        f"Why them: {contact.get('why_them','')}\n"
        f"Role being applied for: {job['title']} ({job['location']})\n"
        f"Posting: {llm.trim(description or job['description'] or '', 1200)}\n\n"
        f"Angle for this email: {angle}\n\n"
        f"Sender: {p.name}, {p.location}\n"
        f"Their background: {p.story}\n"
        f"Their resume:\n{llm.trim(p.resume_text, 2000)}"
    )
    text = llm.ask(
        prompt, system=_SYSTEM, model=p.model_for("write"), effort=p.effort, max_tokens=1500
    ).text

    subject, body = _split(text)
    return {"subject": subject, "body": _sign(body, p), "variant": variant}


def _split(text: str) -> tuple[str, str]:
    m = re.search(r"SUBJECT:\s*(.+?)\s*\n+BODY:\s*\n?(.*)", text, re.S)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    lines = text.strip().split("\n")
    return lines[0][:78], "\n".join(lines[1:]).strip()


def _sign(body: str, p: config.Profile) -> str:
    links = "\n".join(f"{k}: {v}" for k, v in p.links.items() if v)
    tail = f"\n\n{p.name}"
    if p.phone:
        tail += f"\n{p.phone}"
    if links:
        tail += f"\n{links}"
    return body.rstrip() + tail


def draft(p: config.Profile, contact: dict[str, Any], job: Any, description: str = "") -> dict[str, Any]:
    """Compose and file a draft. Respects the profile's daily cap."""
    if db.drafted_today(p.name) >= p.daily_draft_cap:
        db.log("draft_capped", p.name, job["id"], cap=p.daily_draft_cap)
        return {"status": "capped"}

    msg = compose(p, contact, job, description)
    location = _to_gmail(p, contact, msg) or _to_file(p, contact, msg)
    draft_id = db.save_draft({
        "contact_id": contact.get("id"), "job_id": job["id"], "profile": p.name,
        "subject": msg["subject"], "body": msg["body"], "variant": msg["variant"],
        "location": location,
    })
    db.log("draft", p.name, job["id"], to=contact["email"], location=location)
    return {"status": "drafted", "id": draft_id, "location": location, **msg}


def _mime(p: config.Profile, contact: dict[str, Any], msg: dict[str, str]) -> EmailMessage:
    m = EmailMessage()
    m["To"] = f"{contact['name']} <{contact['email']}>"
    m["From"] = f"{p.name} <{p.email}>" if p.email else p.name
    m["Subject"] = msg["subject"]
    m.set_content(msg["body"])
    return m


def _to_file(p: config.Profile, contact: dict[str, Any], msg: dict[str, str]) -> str:
    out = config.home() / "drafts" / p.name
    out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", f"{contact['company']}-{contact['name']}".lower()).strip("-")
    path = out / f"{slug}.eml"
    path.write_bytes(bytes(_mime(p, contact, msg)))
    return str(path)


def _to_gmail(p: config.Profile, contact: dict[str, Any], msg: dict[str, str]) -> str:
    """File the draft in Gmail. Returns '' if Gmail is not set up -- the caller
    falls back to an .eml file, so outreach never blocks on OAuth."""
    creds = gmail_credentials()
    if creds is None:
        return ""
    try:
        from googleapiclient.discovery import build

        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        raw = base64.urlsafe_b64encode(bytes(_mime(p, contact, msg))).decode()
        made = service.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
        return f"gmail:{made['id']}"
    except Exception as exc:
        db.log("gmail_error", p.name, error=str(exc))
        return ""


def gmail_credentials():
    """Load or run the Gmail OAuth flow. Needs credentials.json in ~/.jobfleet.

    Scope is compose-only: this can create drafts and cannot send, read, or
    delete mail. That limit is enforced by Google, not by this code.
    """
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        return None

    home = config.home()
    secrets, token = home / "credentials.json", home / "gmail_token.json"
    if not secrets.exists():
        return None

    creds = None
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), GMAIL_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        creds = InstalledAppFlow.from_client_secrets_file(str(secrets), GMAIL_SCOPES).run_local_server(port=0)
    token.write_text(creds.to_json(), encoding="utf-8")
    return creds


def gmail_ready() -> bool:
    return (config.home() / "credentials.json").exists()


def drafts_folder(p: config.Profile) -> Path:
    return config.home() / "drafts" / p.name
