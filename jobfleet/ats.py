"""Does the tailored resume actually contain what the posting asks for?

This is a deterministic keyword-coverage check. No model call, no cost, runs in
about a millisecond. It exists because the expensive part of a bad application
is not the tokens, it is the slot: a resume that misses the posting's own
vocabulary gets filtered before a human reads it, and you never find out.

It is a heuristic and it says so. It cannot tell whether you are actually good
at Kubernetes -- only whether the word survived the rewrite. Used as a gate
before submitting, that is still worth having.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

# Words that appear in every posting and mean nothing for matching.
_STOP = frozenset("""
a an the and or but if then than that this those these of in on at to for with by from as is are
was were be been being have has had do does did will would shall should can could may might must
you your we our us they their he she it its not no yes all any some more most other such only own
same so too very just about into over under again further once here there when where why how what
which who whom role job position candidate company team work working experience years year strong
excellent good great ability able help helping including include includes etc across within using
use used uses new well plus preferred required requirements responsibilities qualifications you'll
we're join looking seeking ideal opportunity environment culture benefits salary apply application
""".split())

_WORD = re.compile(r"[a-z][a-z0-9+#.\-]{1,}")
# Things that look like real technical tokens even though they are short or odd.
_KEEPERS = frozenset("go r c c++ c# js ts ml ai aws gcp k8s sql api ci cd etl llm sre qa ux ios".split())


def _tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if len(w) > 1]


def _terms(text: str, limit: int = 40) -> list[str]:
    """Pull the terms a posting actually leans on: frequent, non-generic words
    plus two-word phrases that repeat."""
    words = _tokens(text)
    singles = Counter(w for w in words if (w not in _STOP and len(w) > 2) or w in _KEEPERS)
    pairs = Counter(
        f"{a} {b}"
        for a, b in zip(words, words[1:])
        if a not in _STOP and b not in _STOP and len(a) > 2 and len(b) > 2
    )
    ranked = [(t, n) for t, n in pairs.items() if n >= 2]
    ranked += [(t, n) for t, n in singles.items() if n >= 2]
    ranked.sort(key=lambda tn: (-tn[1], tn[0]))
    out, seen = [], set()
    for term, _ in ranked:
        # Skip a single word already covered by a phrase we kept.
        if any(term in kept_term for kept_term in seen):
            continue
        out.append(term)
        seen.add(term)
        if len(out) >= limit:
            break
    return out


def coverage(resume_text: str, posting_text: str, limit: int = 40) -> dict[str, Any]:
    """How much of the posting's own vocabulary survived into the resume."""
    wanted = _terms(posting_text, limit)
    if not wanted:
        return {"score": 1.0, "matched": [], "missing": [], "terms": 0,
                "note": "posting too short to analyse"}
    hay = " ".join(_tokens(resume_text))
    matched = [t for t in wanted if t in hay]
    missing = [t for t in wanted if t not in hay]
    return {
        "score": round(len(matched) / len(wanted), 3),
        "matched": matched,
        "missing": missing,
        "terms": len(wanted),
        "note": "keyword overlap only -- it cannot judge whether the claim is true",
    }


def verdict(score: float) -> str:
    if score >= 0.6:
        return "strong"
    if score >= 0.4:
        return "ok"
    return "weak"


def improve_hint(report: dict[str, Any]) -> str:
    """One line the resume step can feed back into a retry."""
    missing = report.get("missing", [])[:12]
    if not missing:
        return ""
    return (
        "The posting leans on these terms and the draft does not use them: "
        + ", ".join(missing)
        + ". Work in only the ones the candidate's real experience supports. "
        "Do not add a skill they do not have."
    )
