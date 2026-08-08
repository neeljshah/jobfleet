"""Per-person configuration, paths, and the kill switch.

Every friend gets their own profile YAML. Nothing in this repo is personal to
one user -- the profile is the only place identity lives.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

HOME = Path(os.environ.get("JOBFLEET_HOME", Path.home() / ".jobfleet"))
STOP_FILE = HOME / "STOP"


def home() -> Path:
    HOME.mkdir(parents=True, exist_ok=True)
    return HOME


def stopped() -> bool:
    """Kill switch. Anyone can `touch ~/.jobfleet/STOP` to halt every loop."""
    return STOP_FILE.exists()


def stop() -> None:
    home()
    STOP_FILE.write_text("stopped\n", encoding="utf-8")


def resume() -> None:
    STOP_FILE.unlink(missing_ok=True)


class Halted(RuntimeError):
    """Raised when the kill switch is set mid-run."""


def check_stop() -> None:
    if stopped():
        raise Halted(f"kill switch is set ({STOP_FILE}) -- run `jobfleet resume` to clear")


@dataclass
class Profile:
    """One person's setup. Loaded from profiles/<name>.yaml."""

    name: str = "unnamed"
    email: str = ""
    phone: str = ""
    location: str = ""
    links: dict[str, str] = field(default_factory=dict)

    # What they want
    industry: str = ""  # "nursing", "graphic design", "commercial real estate"...
    titles: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    remote_ok: bool = True
    min_salary: int = 0
    seniority: str = ""

    # Source material
    resume_path: str = ""
    sources: list[str] = field(default_factory=list)  # github, portfolio, pubs, site
    story: str = ""  # free text: background, wins, what they're after
    evidence: str = ""  # written by `jobfleet enrich` from the sources above
    answers: dict[str, str] = field(default_factory=dict)  # canned form answers
    boards: list[str] = field(default_factory=list)  # industry job boards to search

    @property
    def background(self) -> str:
        """Everything true about this person, for prompts that write on their behalf."""
        parts = [self.story, self.evidence]
        return "\n\n".join(p.strip() for p in parts if p and p.strip())

    # Behaviour
    auto_submit: bool = True
    daily_apply_cap: int = 40
    daily_draft_cap: int = 25
    headless: bool = False
    require_login: list[str] = field(default_factory=list)

    # Cost / routing
    models: dict[str, str] = field(default_factory=dict)
    effort: str = "medium"

    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def resume_text(self) -> str:
        if not self.resume_path:
            return ""
        p = Path(self.resume_path).expanduser()
        if not p.exists():
            return ""
        if p.suffix.lower() == ".pdf":
            return _pdf_text(p)
        return p.read_text(encoding="utf-8", errors="replace")

    def model_for(self, job: str) -> str:
        """Route a task class to a model. Profile can override any of these."""
        defaults = {
            "judge": "claude-opus-5",     # final review, tricky essays
            "write": "claude-sonnet-5",   # resumes, emails, form answers
            "read": "claude-sonnet-5",    # research, extraction
            "sort": "claude-haiku-4-5",   # classification, dedupe, scoring
        }
        return self.models.get(job, defaults.get(job, "claude-sonnet-5"))


def _pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)


def profiles_dir() -> Path:
    env = os.environ.get("JOBFLEET_PROFILES")
    if env:
        return Path(env)
    local = Path(__file__).resolve().parent.parent / "profiles"
    return local if local.exists() else home() / "profiles"


def load(name: str | None = None) -> Profile:
    """Load a profile by name. Defaults to $JOBFLEET_PROFILE, else the only one."""
    name = name or os.environ.get("JOBFLEET_PROFILE", "")
    d = profiles_dir()
    if not name:
        found = sorted(p for p in d.glob("*.yaml") if p.stem != "example")
        if len(found) != 1:
            raise SystemExit(
                f"pick a profile: JOBFLEET_PROFILE=<name> (found {[p.stem for p in found]} in {d})"
            )
        path = found[0]
    else:
        path = d / f"{name}.yaml"
    if not path.exists():
        raise SystemExit(f"no profile at {path} -- copy profiles/example.yaml and edit it")

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    known = {f for f in Profile.__dataclass_fields__ if f != "raw"}
    prof = Profile(**{k: v for k, v in data.items() if k in known}, raw=data)
    prof.raw["_file"] = path.stem  # so `jobfleet enrich` can write back here
    if prof.name == "unnamed":
        prof.name = path.stem
    return prof
