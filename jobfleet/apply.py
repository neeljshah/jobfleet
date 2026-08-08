"""Driving Chrome to fill and submit applications.

Uses a persistent browser profile, so each person logs into LinkedIn, Greenhouse,
Workday and friends once by hand and every run after that is already signed in.

The form filler is generic rather than per-portal: it reads whatever controls are
on the page, asks Claude to map each one to a value from the profile, fills them,
and screenshots the result. That handles portals nobody has written an adapter
for, which is most of them.

`auto_submit` in the profile decides whether it presses the button. When it is
false, everything is filled and screenshotted and left for a human.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from . import answers, config, db, discover, llm, pool, resume

# Read every labelled control on the page, with enough context to answer it.
_SCRAPE = """
() => {
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const label = el => {
    if (el.labels && el.labels.length) return el.labels[0].innerText;
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    const wrap = el.closest('label, .field, [class*=field], [class*=form-group], li, fieldset');
    if (wrap) return wrap.innerText.slice(0, 220);
    return el.placeholder || el.name || '';
  };
  const out = [];
  document.querySelectorAll('input, textarea, select').forEach((el, i) => {
    if (!vis(el)) return;
    const t = (el.type || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset'].includes(t)) return;
    el.setAttribute('data-jf', 'f' + i);
    out.push({
      ref: 'f' + i, tag: el.tagName.toLowerCase(), type: t,
      label: (label(el) || '').replace(/\\s+/g, ' ').trim().slice(0, 200),
      required: el.required || el.getAttribute('aria-required') === 'true',
      value: el.value || '',
      // React/Greenhouse render dropdowns as text inputs with role=combobox.
      // They look fillable and are not: typing into one leaves the underlying
      // value unset, so the field silently stays empty.
      combobox: el.getAttribute('role') === 'combobox'
        || el.getAttribute('aria-haspopup') === 'true'
        || el.getAttribute('aria-autocomplete') === 'list',
      options: el.tagName === 'SELECT'
        ? [...el.options].map(o => o.text.trim()).slice(0, 40) : []
    });
  });
  return out;
}
"""

MAP_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ref": {"type": "string"},
                    "value": {"type": "string"},
                    "needs_writing": {"type": "boolean"},
                    "skip": {"type": "boolean"},
                },
                "required": ["ref", "value", "needs_writing", "skip"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["fields"],
    "additionalProperties": False,
}

_APPLY_WORDS = re.compile(r"^\s*(apply|apply now|apply for this job|easy apply|start application)\s*$", re.I)
_SUBMIT_WORDS = re.compile(r"^\s*(submit|submit application|send application|finish|complete application)\s*$", re.I)


def browser(p: config.Profile):
    """Persistent Chrome context, one per person. Caller must close it."""
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    user_dir = config.home() / "chrome" / p.name
    user_dir.mkdir(parents=True, exist_ok=True)
    ctx = pw.chromium.launch_persistent_context(
        str(user_dir),
        channel="chrome",
        headless=p.headless,
        args=["--disable-blink-features=AutomationControlled"],
        viewport={"width": 1440, "height": 960},
    )
    ctx._jf_playwright = pw  # so close() can stop the driver too
    return ctx


def close(ctx) -> None:
    ctx.close()
    getattr(ctx, "_jf_playwright", None) and ctx._jf_playwright.stop()


def login(p: config.Profile, urls: list[str] | None = None) -> None:
    """Open the sites that need a human login once, and wait."""
    ctx = browser(p)
    try:
        for url in urls or p.require_login or ["https://www.linkedin.com/login"]:
            ctx.new_page().goto(url, wait_until="domcontentloaded")
        print("Log in to each tab, then press Enter here. Sessions persist after this.")
        input()
    finally:
        close(ctx)


def _open_form(page) -> None:
    """Click through to the actual form if the page is a posting with an Apply button."""
    for el in page.get_by_role("button").all() + page.get_by_role("link").all():
        try:
            if _APPLY_WORDS.match(el.inner_text() or ""):
                el.click(timeout=4000)
                page.wait_for_load_state("domcontentloaded")
                page.wait_for_timeout(1500)
                return
        except Exception:
            continue


def _plan(p: config.Profile, fields: list[dict], job: Any, description: str) -> list[dict]:
    """Ask the model to map each control to a value from the profile."""
    system = (
        "You map job application form fields to a candidate's information.\n"
        "For each field return the exact text to type, or the exact option text "
        "for a select.\n"
        "- Use only what the profile provides. Never invent an employer, a date, "
        "a salary, or a work-authorization answer.\n"
        "- Set needs_writing=true for open-ended boxes (cover letter, 'why this "
        "company', 'tell us about a time') -- those get written separately.\n"
        "- Set skip=true for fields you cannot answer from the profile, and for "
        "anything already correctly filled.\n"
        "- Leave file upload fields alone: skip=true.\n"
        "Return one entry per ref, exactly once."
    )
    prompt = (
        f"Role: {job['title']} at {job['company']} ({job['location']})\n"
        f"Posting: {llm.trim(description, 1000)}\n\n"
        f"Candidate:\n  name: {p.name}\n  email: {p.email}\n  phone: {p.phone}\n"
        f"  location: {p.location}\n  links: {json.dumps(p.links)}\n"
        f"  known answers: {json.dumps(p.answers)}\n"
        f"  background: {llm.trim(p.background, 800)}\n\n"
        f"Form fields:\n{json.dumps(fields, indent=1)[:12000]}"
    )
    return llm.ask(
        prompt, system=system, model=p.model_for("write"), effort=p.effort,
        max_tokens=6000, schema=MAP_SCHEMA,
    ).json().get("fields", [])


def _fill(page, p: config.Profile, plan: list[dict], fields: dict[str, dict], job, description) -> dict:
    filled, unanswered = 0, []
    for item in plan:
        field = fields.get(item["ref"])
        if not field or item.get("skip"):
            if field and field.get("required") and not field.get("value"):
                unanswered.append(field["label"])
            continue
        value = item.get("value", "")
        if item.get("needs_writing"):
            value = answers.answer(p, field["label"], job=job, description=description)
        if not value:
            if field.get("required"):
                unanswered.append(field["label"])
            continue
        try:
            set_field(page, item["ref"], field, value)
            filled += 1
        except Exception as exc:
            db.log("fill_error", p.name, job["id"], field=field["label"], error=str(exc)[:200])
    return {"filled": filled, "unanswered": unanswered}


def set_field(page, ref: str, field: dict, value: str) -> None:
    """Put `value` into one control, by whatever interaction that control needs.

    Raises on failure so callers can record it rather than reporting a fill that
    did not happen.
    """
    loc = page.locator(f'[data-jf="{ref}"]')
    if field.get("combobox"):
        _set_combobox(page, loc, str(value))
    elif field["tag"] == "select":
        loc.select_option(label=str(value), timeout=4000)
    elif field["type"] in ("checkbox", "radio"):
        if str(value).strip().lower() in ("yes", "true", "1", "on", "checked"):
            loc.check(timeout=4000)
    else:
        loc.fill(str(value), timeout=4000)


def _set_combobox(page, loc, value: str) -> None:
    """Open the dropdown, type, and pick the option -- the only thing these
    widgets respond to. Typing alone leaves the real value unset.

    Options are scoped to the listbox this input owns via aria-controls/owns.
    A page-wide `[role=option]` search picks up whatever other widget happens to
    be open: typing "May" into an end-date month matched "Mayotte" in the phone
    country list, which is a wrong value silently entered into a real
    application.
    """
    loc.click(timeout=5000)
    try:
        loc.fill("", timeout=2000)
    except Exception:
        pass
    loc.type(value, delay=25)
    page.wait_for_timeout(700)

    listbox_id = loc.get_attribute("aria-controls") or loc.get_attribute("aria-owns")
    scope = page.locator(f'#{listbox_id}') if listbox_id else None
    options = scope.locator('[role="option"]') if scope and scope.count() else None

    if options and options.count():
        exact = options.filter(has_text=re.compile(rf"^\s*{re.escape(value)}\s*$", re.I))
        (exact.first if exact.count() else options.first).click(timeout=4000)
    else:
        # No addressable listbox: let the widget's own highlight decide, which
        # is what a person pressing Enter would get.
        page.keyboard.press("Enter")
    page.wait_for_timeout(250)


def _upload(page, resume_path: str) -> int:
    n = 0
    for handle in page.locator('input[type="file"]').all():
        try:
            handle.set_input_files(resume_path, timeout=5000)
            n += 1
        except Exception:
            continue
    return n


def _submit(page) -> bool:
    for btn in page.get_by_role("button").all():
        try:
            if _SUBMIT_WORDS.match(btn.inner_text() or ""):
                btn.click(timeout=6000)
                page.wait_for_load_state("networkidle", timeout=20000)
                return True
        except Exception:
            continue
    return False


def apply_to(p: config.Profile, job: Any, ctx=None) -> dict[str, Any]:
    """Fill (and, if configured, submit) one application. Returns a result dict."""
    config.check_stop()
    own_ctx = ctx is None
    ctx = ctx or browser(p)
    shots = config.home() / "screenshots" / p.name
    shots.mkdir(parents=True, exist_ok=True)
    page = ctx.new_page()
    result: dict[str, Any] = {"job_id": job["id"], "status": "failed"}

    try:
        page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2000)
        _open_form(page)

        description = discover.describe(job)
        resume_path, variant = resume.prepare(p, job, description)
        result["variant"] = variant
        result["resume_path"] = resume_path

        raw = page.evaluate(_SCRAPE)
        if not raw:
            result.update(status="skipped", detail="no form fields found on page")
            return _finish(p, job, result, page, shots, own_ctx, ctx)

        fields = {f["ref"]: f for f in raw}
        outcome = _fill(page, p, _plan(p, raw, job, description), fields, job, description)
        result.update(outcome)
        result["uploaded"] = _upload(page, resume_path)

        shot = shots / f"{job['id']}-filled.png"
        page.screenshot(path=str(shot), full_page=True)
        result["screenshot"] = str(shot)

        if outcome["unanswered"]:
            # A required question we could not answer honestly. Leave it for a human.
            result.update(status="filled", detail=f"unanswered required: {outcome['unanswered'][:5]}")
        elif not p.auto_submit:
            result.update(status="filled", detail="auto_submit disabled in profile")
        elif _submit(page):
            page.wait_for_timeout(2500)
            page.screenshot(path=str(shots / f"{job['id']}-submitted.png"), full_page=True)
            result.update(status="submitted", detail="submitted")
        else:
            result.update(status="filled", detail="no submit button found")
    except Exception as exc:
        result["detail"] = f"{type(exc).__name__}: {exc}"[:400]
    return _finish(p, job, result, page, shots, own_ctx, ctx)


def _finish(p, job, result, page, shots, own_ctx, ctx) -> dict[str, Any]:
    if "screenshot" not in result:
        try:
            shot = shots / f"{job['id']}-{int(time.time())}.png"
            page.screenshot(path=str(shot), full_page=True)
            result["screenshot"] = str(shot)
        except Exception:
            pass
    db.record_application(job["id"], p.name, result["status"], **result)
    db.log("apply", p.name, job["id"], **{k: v for k, v in result.items() if k != "resume_path"})
    try:
        page.close()
    except Exception:
        pass
    if own_ctx:
        close(ctx)
    return result


def prewarm(p: config.Profile, jobs: list[Any]) -> None:
    """Do all the thinking before opening the browser.

    Reading a posting and tailoring a resume are independent per job, so they run
    in parallel here and land in the cache. The browser loop that follows is
    necessarily sequential -- one Chrome window, one form at a time -- and it now
    finds every description and resume already prepared instead of waiting on a
    model call between each page.
    """
    if len(jobs) < 2:
        return

    def one(job):
        description = discover.describe(job)
        resume.prepare(p, job, description)

    pool.par_map(one, jobs, label="prewarm")


def _per_company_ok(p: config.Profile, job: Any, limit: int = 3) -> bool:
    """Three applications to one company in a day reads as a bot, because it is."""
    n = db.rows(
        "SELECT COUNT(*) n FROM applications a JOIN jobs j ON j.id=a.job_id "
        "WHERE a.profile=? AND j.company=? AND a.at > ?",
        (p.name, job["company"], time.time() - 86400),
    )[0]["n"]
    return n < limit


def run(p: config.Profile, jobs: list[Any], *, cap: int | None = None) -> list[dict[str, Any]]:
    """Apply to a list of jobs in one browser session, respecting the daily cap."""
    cap = cap if cap is not None else p.daily_apply_cap
    prewarm(p, jobs)

    ctx, out = browser(p), []
    try:
        for job in jobs:
            if config.stopped():
                db.log("halted", p.name, reason="kill switch")
                break
            if db.applied_today(p.name) >= cap:
                db.log("apply_capped", p.name, cap=cap)
                break
            if not _per_company_ok(p, job):
                db.log("company_throttled", p.name, job["id"], company=job["company"])
                continue
            out.append(apply_to(p, job, ctx=ctx))
    finally:
        close(ctx)
    return out


def resume_dir() -> Path:
    return config.home() / "resumes"
