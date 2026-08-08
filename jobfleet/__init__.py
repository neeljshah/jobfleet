"""jobfleet -- a job search that runs itself, on your own machine.

Toolkit layer (useful on its own, for anything):
    jobfleet.llm      model routing, prompt caching, token accounting
    jobfleet.cache    sqlite disk cache with TTLs
    jobfleet.search   deep web research returning structured, sourced JSON

Job search layer:
    jobfleet.discover  find and score openings
    jobfleet.resume    tailor a resume per posting
    jobfleet.apply     drive Chrome to fill and submit
    jobfleet.people    find the human to contact, and their email
    jobfleet.outreach  draft the email (drafts only, never auto-send)
    jobfleet.board     shared job pool across friends, with dedupe
    jobfleet.analytics which angle actually gets replies
"""

__version__ = "0.1.0"
__all__ = [
    "analytics", "answers", "apply", "board", "cache", "config",
    "db", "discover", "llm", "outreach", "people", "resume", "search",
]
