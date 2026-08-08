# Architecture

## The shape of it

Two layers. The bottom one is a general-purpose toolkit that happens to be
useful for anything; the top one is a job search built on it.

```
  ┌─ toolkit ─────────────────────────────────────────────┐
  │  llm.py     routing · prompt caching · spend ceiling   │
  │  cache.py   sqlite disk cache with TTLs                │
  │  search.py  deep web research, structured and sourced  │
  │  pool.py    parallelism that respects the kill switch  │
  │  db.py      sqlite store, locked writes                │
  └───────────────────────────┬───────────────────────────┘
                              │
  ┌─ job search ──────────────┴───────────────────────────┐
  │  sources → discover → resume/ats → apply              │
  │                    ↘  people → outreach               │
  │  board · analytics · dashboard · schedule · setup     │
  └───────────────────────────────────────────────────────┘
```

## Data flow through one cycle

```
profiles/you.yaml
      │
      ├─ sources.py ──── GitHub API, portfolio pages ──→ evidence brief
      │                                                       │
      ▼                                                       ▼
  discover.find()          12-14 parallel web searches    (folded into
      │                                                    every prompt)
      ▼
  discover.score()         one batched Haiku call
      │
      ▼
  db.jobs  ←──────────────→  board.json  (shared with friends)
      │
      ▼
  apply.prewarm()          descriptions + resumes, in parallel
      │                    ├─ discover.describe()  (cached page read)
      │                    └─ resume.prepare()
      │                         ├─ tailor       (model)
      │                         ├─ ats.coverage (free, deterministic)
      │                         └─ as_pdf
      ▼
  apply.run()              ONE Chrome window, sequential
      │                    ├─ _open_form   click through to the form
      │                    ├─ _SCRAPE      read every visible control
      │                    ├─ _plan        map controls → values (model)
      │                    ├─ answers      canned first, then model
      │                    ├─ _upload      the tailored resume
      │                    ├─ screenshot
      │                    └─ _submit      if auto_submit and nothing unanswered
      ▼
  db.applications
      │
      ▼
  people.prospect()        parallel per company
      │                    ├─ find_people    who owns the req
      │                    └─ resolve_email  published, or a confirmed pattern
      ▼
  outreach.draft()         → Gmail drafts, or .eml files
      │
      ▼
  YOU press send  →  jobfleet mark <id> sent  →  analytics
```

## Why each shape

**Discovery is search-driven, not scraper-driven.** Job boards change markup
constantly and block scrapers; the same postings are indexed and readable. This
trades a little precision for near-zero maintenance, which is the right trade
for something friends run unattended.

**The form filler is generic, not per-portal.** It reads whatever controls exist
and maps them. A per-portal adapter is more accurate for the five portals someone
bothers to write, and useless for the long tail — which is most applications.

**Job IDs are content fingerprints.** `sha256(company|title|normalized-url)`.
Two people who find the same posting produce the same ID, which is what makes
cross-person dedupe work with no server.

**The shared board is a file.** Atomic writes, last-writer-wins claims. Two
friends claiming within one sync interval can both proceed; two applications to
one posting is mildly awkward, and avoiding it entirely would mean running a
server. That trade is deliberate.

**Parallel where independent, sequential where not.** Searches and people
research fan out. The browser does not — one window, one form at a time — so all
the model work it needs is done *before* it opens.

## Cost and speed levers, in order of size

1. **Model routing** (`Profile.model_for`). Bulk scoring on Haiku instead of
   Opus is the single biggest saving in the system.
2. **Prompt caching.** The stable system block carries a breakpoint, so a long
   shared preamble bills at ~0.1x after the first call. The breakpoint is only
   set when the prefix can clear the per-model minimum (512 tokens on Opus 5,
   1024 on Sonnet 5, 4096 on Haiku) — below that it silently does nothing while
   still charging the write premium, so setting it blindly is a cost bug.
3. **Disk cache.** Identical requests inside the TTL never leave the machine.
   Re-running after a profile tweak is nearly free for the parts that did not
   change.
4. **Parallelism.** Does not reduce cost; turns a 20-minute cycle into 3.
5. **`effort:`.** Real, but smaller than the above, and it trades quality.

## Invariants

Break these and something breaks quietly:

| Invariant | Enforced by | If violated |
|---|---|---|
| No fabricated facts about the person | every system prompt | interviews lost, domains burned |
| Unanswerable required question stops the submit | `apply._fill` → `unanswered` | wrong answers on legal questions |
| Outreach is drafted, never sent | no send path exists | deliverability collapse |
| Kill switch checked before every model call | `config.check_stop()` | `stop` stops meaning what it says |
| Writes go through the lock | `db.write`, `cache.put` | interleaved writes across workers |
| Model capability guards | `llm._build` | 400s on Haiku |
| Spend ceiling | `llm.check_budget()` | surprise bills |
| Positional-only leading params on splat targets | `db.log`, `db.record_application` | TypeError on live paths only |

## Storage

Everything is under `~/.jobfleet/` (override with `JOBFLEET_HOME`):

```
jobfleet.db     jobs, applications, contacts, drafts, events
cache.db        LLM responses, page fetches, token counts, GitHub reads
resumes/<you>/  tailored resumes, .txt and .pdf
screenshots/    every filled form, before and after submit
drafts/<you>/   .eml files when Gmail is not configured
chrome/<you>/   persistent browser profile, so logins survive
STOP            the kill switch, when present
```

The database schema is five tables and is in `db.py`'s `_DDL`. It is small enough
to query directly, and doing so is the fastest way to diagnose a run:

```bash
sqlite3 ~/.jobfleet/jobfleet.db "SELECT kind, COUNT(*) FROM events GROUP BY kind;"
```
