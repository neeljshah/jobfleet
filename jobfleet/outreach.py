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
import time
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
        f"Posting: {llm.trim(description or db.field(job, 'description'), 1200)}\n\n"
        f"Angle for this email: {angle}\n\n"
        f"Sender: {p.name}, {p.location}\n"
        f"Their background: {llm.trim(p.background, 1500)}\n"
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


def send_draft(p: config.Profile, row: Any) -> dict[str, Any]:
    """Send a draft that is already filed in Gmail.

    Off unless the profile sets `auto_send: true`. Read docs/SAFETY.md before
    turning it on: the risk is not that a message is rude, it is that volume
    sending from a personal address gets that address filtered, after which
    every mail you send -- including replies recruiters asked for -- lands in
    junk, silently, for weeks.
    """
    if not p.raw.get("auto_send", False):
        return {"status": "blocked",
                "reason": "auto_send is not enabled in your profile",
                "location": row["location"]}
    if db.rows("SELECT COUNT(*) n FROM drafts WHERE profile=? AND status='sent' AND at>?",
               (p.name, time.time() - 86400))[0]["n"] >= p.daily_draft_cap:
        return {"status": "capped", "cap": p.daily_draft_cap}

    location = row["location"] or ""
    if not location.startswith("gmail:"):
        return {"status": "manual",
                "reason": "this draft is an .eml file, not a Gmail draft; open and send it",
                "location": location}

    creds = gmail_credentials()
    if creds is None:
        return {"status": "error", "reason": "Gmail is not configured"}
    try:
        from googleapiclient.discovery import build

        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        sent = service.users().drafts().send(
            userId="me", body={"id": location.split(":", 1)[1]}
        ).execute()
    except Exception as exc:
        db.log("send_error", p.name, error=str(exc)[:300])
        return {"status": "error", "reason": str(exc)[:300]}

    db.write("UPDATE drafts SET status='sent' WHERE id=?", (row["id"],))
    db.log("sent", p.name, row["job_id"], draft=row["id"], message=sent.get("id"))
    return {"status": "sent", "message_id": sent.get("id"), "subject": row["subject"]}


def gmail_credentials():
    """Load or run the Gmail OAuth flow. Needs credentials.json in ~/.jobfleet.

    The scope is `gmail.compose`, which manages drafts and can send them. It
    cannot read your inbox, your existing mail, or your contacts -- that needs
    `gmail.readonly`, which this never requests. Sending is gated by the
    profile's `auto_send` flag, not by the scope.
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


# --------------------------------------------------------------------------
# Follow-ups
#
# Most replies to cold email come from the second message, not the first. This
# only touches threads you marked as actually sent (`jobfleet mark <id> sent`),
# and it stops after one -- a third unanswered email is not persistence, it is
# a spam complaint waiting to happen.
# --------------------------------------------------------------------------

_FOLLOWUP_SYSTEM = """You write ONE short follow-up to a cold email that got no reply.

- 40 to 70 words. Three sentences is plenty.
- Do not repeat the first email's pitch. Add one new, concrete thing: something \
you noticed about their work, a relevant detail you left out, or a sharper \
version of the ask.
- No guilt, no "just bumping this to the top of your inbox", no "I know you're \
busy". Do not apologise for writing.
- End by making it trivial to decline or redirect.
- Plain sentences. No em dashes. No signature block.

Return the body only. No subject line -- it replies in the same thread."""


def pending_followups(p: config.Profile, days: int = 5) -> list[Any]:
    """Sent emails older than `days` with no reply and no follow-up yet."""
    cutoff = time.time() - days * 86400
    return db.rows(
        """SELECT d.*, c.name, c.email, c.role, j.title, j.company
           FROM drafts d
           LEFT JOIN contacts c ON c.id = d.contact_id
           LEFT JOIN jobs j ON j.id = d.job_id
           WHERE d.profile = ? AND d.status = 'sent' AND d.at < ?
             AND d.variant NOT LIKE 'followup%'
             AND d.job_id NOT IN (
               SELECT job_id FROM drafts WHERE profile = ? AND variant LIKE 'followup%'
             )
           ORDER BY d.at ASC""",
        (p.name, cutoff, p.name),
    )


def followup(p: config.Profile, row: Any) -> dict[str, Any]:
    """Draft a single follow-up to a sent email."""
    config.check_stop()
    body = llm.ask(
        f"The original email, sent {int((time.time() - row['at']) / 86400)} days ago to "
        f"{row['name']} ({row['role']}) at {row['company']} about the {row['title']} role:\n\n"
        f"Subject: {row['subject']}\n{row['body']}\n\n"
        f"Sender background: {llm.trim(p.background, 800)}",
        system=_FOLLOWUP_SYSTEM,
        model=p.model_for("write"),
        effort=p.effort,
        max_tokens=800,
    ).text.strip()

    contact = {"id": row["contact_id"], "name": row["name"] or "", "email": row["email"] or "",
               "company": row["company"] or ""}
    msg = {"subject": f"Re: {row['subject']}", "body": _sign(body, p), "variant": "followup"}
    location = _to_gmail(p, contact, msg) or _to_file(p, contact, msg)
    db.save_draft({
        "contact_id": row["contact_id"], "job_id": row["job_id"], "profile": p.name,
        "subject": msg["subject"], "body": msg["body"], "variant": "followup",
        "location": location,
    })
    db.log("followup", p.name, row["job_id"], to=contact["email"], location=location)
    return {"status": "drafted", "location": location, **msg, "to": contact["email"]}
