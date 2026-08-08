"""`jobfleet setup` -- build a working profile from a resume, in about a minute.

Hand-editing YAML is the step where people stall, so this does it for them: read
the resume, extract the facts that are already in it, ask only the handful of
questions a resume cannot answer, and write the file.

Everything it extracts is shown before it is saved, and the file is plain YAML
afterwards -- this is a faster first draft, not a lock-in.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from . import config, llm

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "email": {"type": "string"},
        "phone": {"type": "string"},
        "location": {"type": "string"},
        "linkedin": {"type": "string"},
        "github": {"type": "string"},
        "website": {"type": "string"},
        "titles": {"type": "array", "items": {"type": "string"}},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "seniority": {"type": "string"},
        "years_experience": {"type": "string"},
        "story": {"type": "string"},
    },
    "required": ["name", "email", "phone", "location", "linkedin", "github", "website",
                 "titles", "keywords", "seniority", "years_experience", "story"],
    "additionalProperties": False,
}

_SYSTEM = """You read a resume and extract what is already in it. You never add \
anything that is not there.

- Contact fields: copy them verbatim. Empty string if the resume does not have one.
- titles: 2-4 job titles this person should realistically be applying for next, \
based on what they have actually done.
- keywords: 4-8 technologies or domains they demonstrably have experience with.
- seniority: one of junior, mid-level, senior, staff -- inferred from scope and \
years, not from job titles alone.
- story: 3-5 sentences in FIRST PERSON, in the plain voice of someone describing \
their own work to a colleague. Concrete: what they owned, the hardest thing they \
shipped, a real number if the resume has one. No adjectives about themselves, no \
"passionate", no "results-driven", no em dashes. This paragraph becomes the \
factual boundary for everything the system writes later, so it must contain only \
what the resume supports."""


def ask(prompt: str, default: str = "") -> str:
    shown = f" [{default}]" if default else ""
    got = input(f"  {prompt}{shown}: ").strip()
    return got or default


def ask_yes(prompt: str, default: bool = True) -> bool:
    got = ask(prompt + " (y/n)", "y" if default else "n").lower()
    return got.startswith("y")


def find_resume() -> str:
    """Look where resumes actually live before making someone type a path."""
    seen = []
    for folder in (Path.home() / "Documents", Path.home() / "Downloads", Path.home() / "Desktop", Path.cwd()):
        if not folder.exists():
            continue
        for pattern in ("*resume*", "*Resume*", "*CV*", "*cv*"):
            seen += [p for p in folder.glob(pattern) if p.suffix.lower() in (".pdf", ".txt", ".md", ".docx")]
    seen = sorted(set(seen), key=lambda p: p.stat().st_mtime, reverse=True)[:5]
    if not seen:
        return ""
    print("\n  Found these. Pick a number, or press Enter to type a path:")
    for i, p in enumerate(seen, 1):
        print(f"    {i}. {p}")
    choice = input("  > ").strip()
    if choice.isdigit() and 1 <= int(choice) <= len(seen):
        return str(seen[int(choice) - 1])
    return ""


def run(profile_name: str = "") -> int:
    print("\njobfleet setup\n" + "-" * 60)

    if not llm.have_credentials():
        print("\n  No Anthropic API key found.")
        print("  Get one at https://console.anthropic.com, then either:")
        print("    set ANTHROPIC_API_KEY=sk-ant-...      (Windows)")
        print("    export ANTHROPIC_API_KEY=sk-ant-...   (macOS/Linux)")
        print("\n  Setup needs it to read your resume. Re-run once it is set.")
        return 1

    path = find_resume() or ask("Path to your resume (.pdf, .txt, .md)")
    path = str(Path(path).expanduser())
    if not Path(path).exists():
        print(f"  Cannot find {path}")
        return 1

    probe = config.Profile(resume_path=path)
    text = probe.resume_text
    if not text.strip():
        if path.lower().endswith(".pdf"):
            print("  Could not read that PDF. Install the reader:  pip install pypdf")
        elif path.lower().endswith(".docx"):
            print("  .docx is not readable directly. Save it as PDF or plain text and re-run.")
        else:
            print("  That file appears to be empty.")
        return 1

    print(f"\n  Reading {Path(path).name} ({len(text):,} characters)...")
    got = llm.ask(
        f"Resume:\n\n{llm.trim(text, 6000)}",
        system=_SYSTEM,
        model="claude-sonnet-5",
        effort="medium",
        max_tokens=3000,
        schema=EXTRACT_SCHEMA,
    ).json()

    print("\n  Here is what I read. Press Enter to accept, or type a correction.\n")
    got["name"] = ask("Name", got.get("name", ""))
    got["email"] = ask("Email", got.get("email", ""))
    got["phone"] = ask("Phone", got.get("phone", ""))
    got["location"] = ask("Location", got.get("location", ""))
    got["seniority"] = ask("Seniority", got.get("seniority", "mid-level"))
    got["titles"] = _list(ask("Roles to target (comma separated)", ", ".join(got.get("titles", []))))
    got["keywords"] = _list(ask("Your core skills (comma separated)", ", ".join(got.get("keywords", []))))

    print("\n  This paragraph is what everything gets written from.")
    print("  It is also the line the system is forbidden to cross.\n")
    for line in _wrap(got.get("story", "")):
        print(f"    {line}")
    if not ask_yes("\n  Does that read as true and specific?", True):
        print("  Type a replacement. Blank line to finish.\n")
        lines = []
        while (line := input("    ")).strip():
            lines.append(line)
        if lines:
            got["story"] = "\n".join(lines)

    print("\n  Now the things a resume does not say.\n")
    locations = _list(ask("Where will you work (comma separated)", f"{got.get('location','')}, remote US"))
    remote_ok = ask_yes("Remote roles ok?", True)
    min_salary = re.sub(r"[^0-9]", "", ask("Minimum salary, numbers only (blank to skip)", ""))
    exclude = _list(ask("Never show me", "unpaid, commission only, staffing agency"))

    print("\n  The questions every application form asks. These are answered")
    print("  for free, and a blank one can stop a submission -- so fill them in.\n")
    answers = {
        "authorized to work": ask("Authorized to work where you're applying?", "Yes"),
        "require sponsorship": ask("Require visa sponsorship?", "No"),
        "notice period": ask("Notice period", "Two weeks"),
        "years of experience": ask("Years of experience", got.get("years_experience", "")),
        "desired salary": ask("Desired salary", min_salary or ""),
        "willing to relocate": ask("Willing to relocate?", "No"),
        "how did you hear": ask("How did you hear about us?", "Company careers page"),
        "pronouns": ask("Pronouns (blank to skip)", ""),
    }
    answers = {k: v for k, v in answers.items() if v}

    print("\n  Applications can submit on their own, or stop after filling the")
    print("  form so you can look first. Either way, a required question that")
    print("  cannot be answered from your file above always stops the submit.\n")
    auto = ask_yes("  Submit automatically?", True)

    slug = profile_name or re.sub(r"[^a-z0-9]", "", (got.get("name", "me").split() or ["me"])[0].lower())
    dest = config.profiles_dir() / f"{slug}.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(_render(got, locations, remote_ok, min_salary, exclude, answers, auto, path), encoding="utf-8")

    print("\n" + "-" * 60)
    print(f"  Wrote {dest}")
    print(f"\n  Set this so you don't have to pass --profile every time:")
    print(f"    Windows:  setx JOBFLEET_PROFILE {slug}")
    print(f"    mac/linux: echo 'export JOBFLEET_PROFILE={slug}' >> ~/.zshrc")
    print("\n  Then:")
    print("    jobfleet doctor        check everything is wired up")
    print("    jobfleet login         sign in once; sessions persist")
    print("    jobfleet run --dry     a full cycle that submits nothing")
    print("    jobfleet dash          watch it, and stop it")
    return 0


def _list(text: str) -> list[str]:
    return [t.strip() for t in text.split(",") if t.strip()]


def _wrap(text: str, width: int = 72) -> list[str]:
    import textwrap

    return [line for para in text.split("\n") for line in textwrap.wrap(para, width) or [""]]


def _kv(key: str, value) -> str:
    """One `key: value` line, correctly quoted and escaped by the YAML dumper.

    Dumping a bare scalar emits a document-end marker (`...`) that corrupts the
    file, so always dump a mapping and take the whole line.
    """
    return yaml.safe_dump({key: value}, sort_keys=False, allow_unicode=True,
                          default_flow_style=False).rstrip()


def _nested(value, indent: int = 2) -> str:
    """A nested block, indented to sit under its parent key."""
    if not value:
        return " " * indent + ("[]" if isinstance(value, list) else "{}")
    text = yaml.safe_dump(value, sort_keys=False, allow_unicode=True,
                          default_flow_style=False).rstrip()
    pad = " " * indent
    return "\n".join(pad + line for line in text.splitlines())


def _render(got, locations, remote_ok, min_salary, exclude, answers, auto, resume_path,
            industry: str = "", sources: list[str] | None = None) -> str:
    story = "\n".join(f"  {line}" for line in (got.get("story", "") or "").split("\n"))
    links = {k: got.get(k, "") for k in ("linkedin", "github", "website") if got.get(k)}
    return f"""# Written by `jobfleet setup`. Plain YAML -- edit it any time.
# This is the only file with your name in it, and it is gitignored.

{_kv('name', got.get('name', ''))}
{_kv('email', got.get('email', ''))}
{_kv('phone', got.get('phone', ''))}
{_kv('location', got.get('location', ''))}
links:
{_nested(links)}

# ---- what you want ----
{_kv('industry', industry or got.get('industry', ''))}
titles:
{_nested(got.get('titles', []))}
keywords:
{_nested(got.get('keywords', []))}
exclude:
{_nested(exclude)}
locations:
{_nested(locations)}
{_kv('remote_ok', bool(remote_ok))}
{_kv('min_salary', int(min_salary) if str(min_salary).isdigit() else 0)}
{_kv('seniority', got.get('seniority', 'mid-level'))}

# ---- your material ----
{_kv('resume_path', resume_path)}

# Anything else that proves what you can do: a GitHub profile, a portfolio, a
# publication list, a Behance, a personal site. `jobfleet enrich` reads these
# and folds the evidence into your story and keywords.
sources:
{_nested(sources or [])}

# The factual boundary for everything written below. Edit freely; the more
# specific and true this is, the better every email and resume gets.
story: |
{story}

# Answered for free, with no model call. A blank REQUIRED answer stops a
# submission rather than being guessed at, so adding more here means more
# applications go through untouched.
answers:
{_nested(answers)}

# ---- behaviour ----
{_kv('auto_submit', bool(auto))}
daily_apply_cap: 40
daily_draft_cap: 25
headless: false

require_login:
  - https://www.linkedin.com/login

# ---- cost ----
# low | medium | high | xhigh | max.  medium is the sweet spot.
effort: medium

# Task-class routing. Bulk scoring on the cheap model is the biggest saving
# in the whole system; only change this if you know why.
models:
  judge: claude-opus-5
  write: claude-sonnet-5
  read: claude-sonnet-5
  sort: claude-haiku-4-5
"""
