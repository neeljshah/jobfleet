"""Resume tailoring.

Reorders and rewords what is already true for the posting in front of it. It
does not add employers, degrees, dates, or skills -- a resume that wins an
interview on a fabricated line loses it in the first ten minutes.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import analytics, ats, config, db, llm

_SYSTEM = """You tailor an existing resume to one job posting.

Hard rules, in priority order:
1. Never add an employer, job title, date range, degree, certification, or \
metric that is not already in the source resume. If the posting wants something \
the candidate lacks, leave it out -- do not manufacture it.
2. You may reorder bullets, reword them in the posting's vocabulary, promote \
relevant experience up the page, and cut material that does not serve this \
application.
3. Keep it to one page of plain text unless the source is clearly longer for a \
reason. Match the source's formatting conventions.
4. Output the resume only. No preamble, no notes, no explanation of changes."""


def tailor(p: config.Profile, job: Any, description: str = "") -> tuple[str, str]:
    """Return (resume_text, variant_name). Variant is tracked for A/B analysis.

    After the first draft, a free keyword check (no model call) measures how much
    of the posting's own vocabulary survived. If coverage is weak, one retry gets
    the misses named explicitly -- still bounded by "only if the candidate's real
    experience supports it".
    """
    source = p.resume_text
    if not source:
        raise SystemExit(f"profile '{p.name}' has no readable resume_path")

    variant = analytics.pick_variant("resume", p.name)
    angle = analytics.VARIANTS["resume"][variant]
    posting = llm.trim(description or db.field(job, "description"), 3000)
    prompt = (
        f"Posting:\n"
        f"  {job['title']} at {job['company']} ({job['location']})\n"
        f"{posting}\n\n"
        f"Emphasis for this version: {angle}\n\n"
        f"Source resume (the only facts you may use):\n{source}"
        + (
            f"\n\nAlso verified, from the candidate's own published work "
            f"(GitHub, portfolio, publications). You may draw on these the same "
            f"way you draw on the resume:\n{llm.trim(p.evidence, 800)}"
            if p.evidence else ""
        )
    )
    text = llm.ask(
        prompt, system=_SYSTEM, model=p.model_for("write"), effort=p.effort, max_tokens=6000
    ).text

    report = ats.coverage(text, posting)
    if ats.verdict(report["score"]) == "weak" and report["terms"] >= 8:
        hint = ats.improve_hint(report)
        retry = llm.ask(
            f"{prompt}\n\nYour previous draft missed terms the posting relies on.\n{hint}",
            system=_SYSTEM, model=p.model_for("write"), effort=p.effort, max_tokens=6000,
        ).text
        if ats.coverage(retry, posting)["score"] > report["score"]:
            text, report = retry, ats.coverage(retry, posting)
        db.log("resume_retry", p.name, job["id"], score=report["score"])

    db.log("ats", p.name, job["id"], score=report["score"], verdict=ats.verdict(report["score"]),
           missing=report["missing"][:10])
    return text, variant


def write_file(p: config.Profile, job: Any, text: str) -> str:
    """Save a tailored resume next to the others and return its path."""
    out = config.home() / "resumes" / p.name
    out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", f"{job['company']} {job['title']}".lower()).strip("-")[:60]
    path = out / f"{slug}.txt"
    path.write_text(text, encoding="utf-8")
    return str(path)


def as_pdf(txt_path: str) -> str:
    """Convert a tailored .txt resume to PDF, because most portals demand one.

    Falls back to the .txt path if reportlab is not installed -- most portals
    accept .txt, and a missing optional dependency should not stop an
    application from going out.
    """
    try:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.units import inch
        from reportlab.pdfgen import canvas
    except ImportError:
        return txt_path

    src = Path(txt_path)
    pdf = src.with_suffix(".pdf")
    c = canvas.Canvas(str(pdf), pagesize=LETTER)
    width, height = LETTER
    x, y = 0.75 * inch, height - 0.75 * inch
    c.setFont("Helvetica", 9.5)
    for line in src.read_text(encoding="utf-8").splitlines():
        if y < 0.75 * inch:
            c.showPage()
            c.setFont("Helvetica", 9.5)
            y = height - 0.75 * inch
        c.drawString(x, y, line[:110])
        y -= 12
    c.save()
    return str(pdf)


def prepare(p: config.Profile, job: Any, description: str = "") -> tuple[str, str]:
    """Tailor, write, convert. Returns (file_path, variant)."""
    config.check_stop()
    text, variant = tailor(p, job, description)
    path = as_pdf(write_file(p, job, text))
    db.log("resume", p.name, job["id"], variant=variant, path=path)
    return path, variant
