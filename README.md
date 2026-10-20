# jobfleet

A job search that runs itself, on your own machine.

It searches the live web for openings, scores them against what you actually
want, tailors your resume to each posting, drives Chrome to fill and submit the
application, finds the specific human who owns the req, and writes them an email
that lands in your drafts.

You read the drafts and press send. That is the whole job.

## Two ways to run it

**With Claude Code, no API key.** Claude is already authenticated through your
subscription, so it does the searching and writing and jobfleet drives the
browser and keeps the records. Clone it, run the installer, then in Claude Code:

```
/jobfleet
```

**With an API key**, for unattended runs on a schedule:

```
jobfleet run
```

Same database, same profile, same screenshots — move between them freely. Agent
mode for the first cycles and hard applications; a key later for the overnight
grind. Details in [docs/AGENT-MODE.md](docs/AGENT-MODE.md).

**It is not a software-jobs tool.** Discovery is built from your own titles,
industry, and the boards your field actually uses — there are worked profiles
for [nursing](profiles/example-nurse.yaml) and [design](profiles/example-designer.yaml)
alongside the software one, and [docs/INDUSTRIES.md](docs/INDUSTRIES.md) covers
healthcare, teaching, finance, trades, legal, nonprofit, and research.

### Documentation

| | |
|---|---|
| [Agent mode](docs/AGENT-MODE.md) | Running it with Claude Code and no API key |
| [Quickstart](docs/QUICKSTART.md) | Ten minutes, no programming needed |
| [Playbook](docs/PLAYBOOK.md) | How to actually run a search: week one, then steady state |
| [Industries](docs/INDUSTRIES.md) | Tuning it for your field, with worked config |
| [Architecture](docs/ARCHITECTURE.md) | Module map, data flow, invariants |
| [Toolkit](docs/TOOLKIT.md) | The llm/cache/search layer, for reuse in any project |
| [Safety](docs/SAFETY.md) | Every limit, and the harm it prevents |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | When something looks wrong |
| [CLAUDE.md](CLAUDE.md) | For Claude Code: how to operate and extend this |

**Using Claude Code?** Open this repo with it. [CLAUDE.md](CLAUDE.md) tells it
how to interview you, tune the system to your industry, read the event log to
diagnose a bad run, and extend the code without breaking the constraints that
matter.

---

## Table of contents

- [What it does, honestly](#what-it-does-honestly)
- [The 5-minute install](#the-5-minute-install)
- [Your profile](#your-profile)
- [Daily use](#daily-use)
- [Letting it run without you](#letting-it-run-without-you)
- [The kill switch](#the-kill-switch)
- [How it works](#how-it-works)
- [The toolkit layer](#the-toolkit-layer)
- [Speed and cost](#speed-and-cost)
- [Running it with friends](#running-it-with-friends)
- [Things it will not do](#things-it-will-not-do)
- [Troubleshooting](#troubleshooting)
- [Extending it](#extending-it)
- [Every command](#every-command)

---

## What it does, honestly

| Step | What happens | Who decides |
|---|---|---|
| **Find** | Searches the live web for openings matching your titles, keywords, and locations. Filters out the aggregator spam. | Automatic |
| **Score** | Rates every posting 0-1 against your profile, with a one-line reason. Runs on the cheap model, in bulk. | Automatic |
| **Tailor** | Rewrites your resume for each posting. Reorders and rewords what is true. Never adds an employer, a degree, or a number. | Automatic |
| **Apply** | Opens Chrome, finds the form, fills every field, uploads the resume, screenshots it, submits. | Automatic (configurable) |
| **Prospect** | Finds the hiring manager or recruiter who owns the req, and verifies their email address. | Automatic |
| **Write** | Drafts a short, specific cold email to that person. | Automatic |
| **Send** | — | **You.** Always. |

Two of those rows deserve a straight answer up front:

**Applications submit on their own.** `auto_submit: true` in your profile means
the bot presses the button. There is one hard exception it enforces regardless:
if a *required* question cannot be answered honestly from your profile, it
fills everything else, screenshots the page, and leaves it for you. It will not
guess at "are you legally authorized to work in the United States."

**Emails do not send on their own.** They go to your Gmail drafts (or an `.eml`
file). This is deliberate and not configurable. Auto-blasting cold email at
volume is how a personal domain gets into spam filters in about a week, and one
bad generated paragraph reaches a real person with your name on it. Everything
up to the send button is automated; the send button is one second of your
judgment at the only step that cannot be undone.

---

## The 5-minute install

You need Python 3.10+, Chrome, and an [Anthropic API key](https://console.anthropic.com).

**Windows**

```powershell
git clone https://github.com/neeljshah/jobfleet
cd jobfleet
powershell -ExecutionPolicy Bypass -File install.ps1
```

**macOS / Linux**

```bash
git clone https://github.com/neeljshah/jobfleet
cd jobfleet
bash install.sh
```

The installer sets up a local virtualenv, installs the Chrome driver, asks for
your API key, and then runs **`jobfleet setup`**, which does the part people
usually stall on: it finds your resume, reads it, and writes your profile for
you. You confirm what it extracted and answer about eight questions a resume
cannot answer ("do you need sponsorship", "notice period"). That is the whole
configuration step.

It touches nothing outside the repo folder and `~/.jobfleet`, and **nothing runs
on a schedule unless you ask it to.**

Then:

```bash
jobfleet doctor      # what is wired up, what is missing, and the fix for each
jobfleet login       # opens LinkedIn etc. once; sessions persist after this
jobfleet run --dry   # a full cycle that submits nothing
jobfleet dash        # control panel, in your browser
```

---

## Your profile

`profiles/<yourname>.yaml` is the only file with your name in it. Everything else
is shared code. It is gitignored, so your details never leave your machine.

`jobfleet setup` writes it from your resume, but it stays plain YAML — open it
whenever you like. The three fields that decide whether this works well or badly:

**`resume_path`** — a `.pdf`, `.txt`, or `.md`. This is the source of truth. The
tailoring step is allowed to reorder and reword it and nothing more.

**`story`** — a paragraph in your own words: what you have done, what you are
proud of, what you are looking for and why. This is what the writing is built
from, and the boundary it is forbidden to cross. Vague story, generic emails.
Be specific and include real numbers:

```yaml
story: |
  Four years building payments infrastructure. Owned the ledger service through
  a migration from a single Postgres box to a sharded setup; cut p99 write
  latency from 900ms to 120ms and it has not paged anyone since.
  Comfortable being the person who gets called at 3am, tired of being the only
  one. Looking for a team with real platform investment, not a title bump.
```

**`sources`** — anything public that proves you can do the work: a GitHub
profile, a portfolio, publications, a personal site. `jobfleet enrich` reads
them and folds real project names and credentials into every resume and email.
In creative and research fields this matters more than the resume does.

**`answers`** — canned answers to the questions every form asks. Keys are matched
as substrings against the question text. These cost nothing, never involve the
model, and are what keeps the bot honest on the questions where a wrong answer
actually matters:

```yaml
answers:
  authorized to work: "Yes"
  require sponsorship: "No"
  notice period: "Two weeks"
  desired salary: "150000"
  willing to relocate: "No, but open to hybrid in Austin"
```

Anything not covered here and not answerable from your resume comes back empty,
and an empty *required* field stops the submission. That is the safety valve —
so the more you fill in here, the more applications go through untouched.

---

## Daily use

Most days this is one command:

```bash
jobfleet run
```

Which is these, in order:

```bash
jobfleet find              # search and score. prints the ranked list.
jobfleet apply             # tailor, fill, submit
jobfleet reach             # find people, draft emails
```

Start with `jobfleet run --dry` for the first few cycles. It does everything
including filling every form completely, screenshots the result to
`~/.jobfleet/screenshots/`, and submits nothing. Look at a few screenshots before
you let it submit.

**Closing the loop.** After you send a draft, and when a reply lands, say so:

```bash
jobfleet mark <job-id> sent
jobfleet mark <job-id> reply
jobfleet mark <job-id> interview
```

Or just press the buttons in `jobfleet dash`, which is easier. This is what turns
the variant table from a log into a feedback loop — it is how the system learns
which resume angle and which email opening actually work for *you*.

**Follow-ups.** Most replies to cold email come from the second message:

```bash
jobfleet followup --after 5
```

One follow-up per thread, only on email you marked as sent, then it stops. A
third unanswered email is not persistence.

**Your records.**

```bash
jobfleet stats             # what is working
jobfleet export            # everything as a CSV
```

---

## Letting it run without you

Two ways. Pick one.

```bash
jobfleet watch --every 6h        # loops in this terminal. close it and it stops.
jobfleet schedule --every 6h     # hands it to the OS. no terminal needed.
```

`schedule` installs a Windows Task Scheduler task, a launchd agent, or a cron
entry depending on your platform. `jobfleet schedule --remove` takes it back out,
and `jobfleet stop` pauses it without touching the schedule at all — a scheduled
run that starts while the kill switch is set exits immediately, having spent
nothing.

Nothing is scheduled unless you run that command.

---

## The kill switch

```bash
jobfleet stop      # everything halts, immediately
jobfleet resume
```

Or press the red button in `jobfleet dash`.

`stop` creates `~/.jobfleet/STOP`. Every loop, every step, and every model call
checks for that file before doing anything. Delete the file, or run `resume`, and
it picks back up. There is no daemon to hunt down and no service to uninstall —
if you delete the repo folder and `~/.jobfleet`, nothing of it remains.

---

## How it works

```
                        ┌──────────────────────────────────┐
 profiles/you.yaml ────▶│  discover  find + score openings │◀── web search
                        └────────────────┬─────────────────┘
                                         ▼
                        ┌──────────────────────────────────┐
                        │  resume    tailor per posting    │
                        └────────────────┬─────────────────┘
                                         ▼
                        ┌──────────────────────────────────┐
                        │  apply     fill · upload · shot  │───▶ Chrome
                        │            · submit              │   (your login)
                        └────────────────┬─────────────────┘
                                         ▼
                        ┌──────────────────────────────────┐
                        │  people    who owns this req?    │◀── web research
                        │  outreach  draft the email       │
                        └────────────────┬─────────────────┘
                                         ▼
                              your Gmail drafts  ──▶  you press send
```

**Discovery is search-driven, not scraper-driven.** Job boards change their
markup constantly and block scrapers on sight. The same postings are indexed and
readable. Fewer moving parts, nothing to keep patched.

**Form filling is generic, not per-portal.** It reads whatever controls are on
the page, maps each one to a value from your profile, and fills them. That
handles the long tail of portals nobody has written an adapter for, which is most
of them.

**Job IDs are content fingerprints.** `sha256(company|title|url)`, normalized.
Two people who find the same req produce the same ID, which is what makes
cross-person dedupe work without a server.

**A/B testing is built in.** Every resume and email is written under a named
variant (`impact`, `keywords`, `narrative`, `compact` for resumes; `specific`,
`problem`, `brief`, `referral` for emails). Selection is epsilon-greedy: 20% of
the time it explores, otherwise it picks the current leader — and a variant with
fewer than 8 results is treated as unknown, so one lucky reply cannot lock in a
bad angle.

**A free keyword check gates every resume.** After tailoring, `ats.py` measures
how much of the posting's own vocabulary survived into the draft. No model call,
no cost, about a millisecond. If coverage is weak, one retry names the misses
explicitly — still bounded by "only if the candidate's real experience supports
it". It is a heuristic and it says so: it cannot tell whether you are good at
Kubernetes, only whether the word survived the rewrite. As a gate before
submitting, that is still worth having, because the expensive part of a bad
application is not the tokens, it is the slot.

---

## The toolkit layer

Three modules are useful on their own, for anything — not just job hunting.

### `jobfleet.llm` — token optimization

Three things save real money, in order of size:

```python
from jobfleet import llm

reply = llm.ask(
    "Classify this posting as backend, frontend, or infra.",
    system=LONG_SHARED_PREAMBLE,   # cached; billed at ~0.1x after the first call
    model="claude-haiku-4-5",      # routing: don't run classification on Opus
    schema={"type": "object", ...} # structured output; .json() cannot fail
)
print(reply.usage.dollars, llm.spend_report())
```

1. **Model routing.** `profile.model_for("sort")` sends bulk classification to
   Haiku and hard judgment calls to Opus. This is the single biggest lever.
2. **Prompt caching.** The stable system block carries a cache breakpoint, so a
   long shared preamble is billed at ~0.1x on every request after the first. The
   breakpoint is only set when the prefix can actually clear the model's minimum
   (512 tokens on Opus 5, 1024 on Sonnet 5, 4096 on Haiku) — below that it
   silently does nothing, so setting it blindly is a bug that costs you the write
   premium for no reads.
3. **Model capability guards.** Haiku rejects adaptive thinking and the effort
   parameter; sending them is a 400. `_build` knows which models take what.

`llm.count()` uses the real token-counting API. Do not estimate Claude tokens
with `tiktoken` — it is OpenAI's tokenizer and undercounts by 15-20% on prose and
much more on code.

### `jobfleet.cache` — disk cache

One sqlite file, TTL per entry, keyed by a sorted hash of the inputs.

```python
from jobfleet import cache
data = cache.memo("weather", {"city": "austin"}, fetch_it, ttl=3600)
cache.stats()   # entries and hits per namespace
cache.sweep()   # drop expired
```

Identical requests inside the TTL never leave the machine. Re-running a plan
after tweaking one step costs nothing for the steps that did not change.

### `jobfleet.search` — deep web search

Runs on Anthropic's server-side `web_search` and `web_fetch` tools, so there is
no second search API key to buy and no scraper to maintain. "Deep" means the
model fans a question into several queries, reads across the results, and
returns structured findings with sources.

```python
from jobfleet import search

people = search.research(
    "Who runs platform engineering at Acme?",
    schema={"type": "object", "properties": {...}},   # guaranteed to match
    effort="high",
)
facts = search.facts("What did Acme ship in 2026?")   # sourced list
page  = search.fetch("https://example.com/careers")   # cached a week
```

Every result is disk-cached, and the research prompt forbids unsourced claims —
an empty field is a correct answer, a plausible fabrication is not.

---

## Running it with friends

Everyone installs their own copy and keeps their own profile. To share finds
without a server, point everyone at one synced folder:

```bash
export JOBFLEET_BOARD="$HOME/Dropbox/jobfleet/board.json"
```

Dropbox, Drive, iCloud, a git repo, a network share — anything that syncs a file.

```bash
jobfleet board push     # publish your good finds
jobfleet board pull     # take everyone else's
jobfleet board status
```

`jobfleet apply` claims a job on the board before applying, so two friends do not
send two applications to the same req. The claim is last-writer-wins on a synced
file: if two people claim within one sync interval, both may think they own it.
That is an accepted failure — two applications to one req is mildly awkward, not
harmful — and avoiding it entirely would mean running a server, which is the
thing this design is trying not to do.

Writes are atomic (write to `.tmp`, then rename), so a half-written board is
never visible to anyone.

---

## Speed and cost

**Cost**, roughly, per full cycle of ~20 applications:

| Step | Model | Rough cost |
|---|---|---|
| Find + score 40 jobs | Haiku for scoring, Sonnet for search | $0.15 - $0.40 |
| Tailor 20 resumes | Sonnet | $0.30 - $0.60 |
| Fill 20 forms | Sonnet | $0.20 - $0.50 |
| Prospect + draft 10 emails | Sonnet at high effort | $0.40 - $0.90 |

Call it **$1 to $2.50 a cycle**, dropping substantially on repeat runs as the
cache fills. `jobfleet stats` shows the live meter, the cache hit rate, and where
it went.

**There is a hard ceiling.** A run stops at $10 by default rather than
discovering the cost of a runaway loop on your statement later. Change it with
`JOBFLEET_MAX_SPEND=25`, or `0` to remove it. A cached answer is free, so being
at the ceiling never blocks work the cache can already serve.

**Speed.** Everything independent runs in parallel:

- All twelve search queries at once, not one after another.
- Every company's people-research at once — the slowest step in a cycle.
- Descriptions and tailored resumes are prepared *before* Chrome opens, so the
  browser loop (necessarily sequential — one window, one form at a time) finds
  everything already done instead of waiting on a model call between pages.

That is the difference between a twenty-minute cycle and a three-minute one.
Six workers by default, which sits comfortably under a personal key's rate
limits; raise it with `JOBFLEET_WORKERS=12` if your tier allows.

The kill switch is checked before every parallel item, so `jobfleet stop` still
stops within one in-flight request rather than at the end of the batch. One item
failing never kills the batch — a single unreachable posting should not end a run.

**Turning the dials:** `effort: low` in your profile cuts cost noticeably;
`effort: high` if the writing is not landing. Model routing (`models:` in the
profile) is the biggest lever of all, and the defaults are already tuned — only
change them if you know why.

---

## Things it will not do

Stated plainly, because a tool that runs on its own should be explicit about
its edges.

- **It does not take over anyone's computer.** Each person installs their own
  copy, on their own machine, and starts it themselves. There is no remote
  control, no beacon, and no auto-start.
- **It does not send email on its own.** Drafts only.
- **It does not invent facts.** Not an employer, not a date, not a degree, not a
  metric, not an email address. Every writing prompt in this repo forbids it, and
  the email finder returns confidence 0 with an empty address rather than a
  plausible guess.
- **It does not answer required questions it cannot support.** It stops instead.
- **It does not defeat CAPTCHAs, bot detection, or login walls.** You log in
  yourself, once, and the session persists.
- **It does not scrape sites that ask not to be scraped.** Discovery goes through
  search; page reads go through the web fetch tool.

Some job boards' terms of service restrict automated applications. That is
between you and the board — check it, and set `auto_submit: false` for sites
where you would rather review first.

---

## Troubleshooting

**`jobfleet doctor` says the API key is missing.** An unset `ANTHROPIC_API_KEY`
does not always mean you have no credentials — an `ant auth login` profile on
disk works too, and doctor checks for both.

**`jobfleet setup` cannot read my resume.** PDFs need `pypdf` (`pip install
'jobfleet[pdf]'`, which the installer does). `.docx` is not readable directly —
save it as PDF or plain text.

**A run stopped saying "spend ceiling reached".** That is the guardrail, not a
bug. `jobfleet stats` shows where it went; raise it with `JOBFLEET_MAX_SPEND=25`
if the number looks right for the work done.

**Rate-limit errors under parallelism.** Lower `JOBFLEET_WORKERS`. The SDK
already retries 429s with backoff, but a small key on a busy tier can still
saturate.

**Applications keep coming back `filled` instead of `submitted`.** Read the
`detail` column in the dashboard. Usually it names a required question your
profile does not cover. Add it to `answers` and re-run.

**The form filler misses fields.** Some portals render the form in an iframe or
build it after a click. Run with `headless: false` and watch — if the Apply
button has unusual wording, the click-through heuristic in `apply._open_form`
may need that phrase added.

**Nothing is running.** Check the kill switch: `jobfleet doctor` shows its state
on the last lines.

**Emails are going to `.eml` files instead of Gmail.** Gmail drafting needs
`credentials.json` in `~/.jobfleet` (a Desktop-app OAuth client from Google Cloud
Console). The scope requested is compose-only — it can create drafts and cannot
send, read, or delete your mail, and Google enforces that, not this code. The
`.eml` fallback opens in any mail client and works fine.

---

## Extending it

Everything is a plain module with no framework underneath. The pieces worth
knowing:

| File | What to change there |
|---|---|
| `config.py` | Profile fields, model routing defaults, the kill switch |
| `llm.py` | Model table, pricing, cache minimums, request shape |
| `search.py` | The research system prompt and its sourcing rules |
| `discover.py` | Search queries and the scoring rubric |
| `apply.py` | Form scraping, the fill plan, Apply/Submit button detection |
| `people.py` | What counts as sufficient evidence for an email address |
| `outreach.py` | The email voice, and the follow-up rules |
| `ats.py` | The keyword-coverage gate and its threshold |
| `analytics.py` | Add a variant: one line in `VARIANTS`, nothing else |
| `pool.py` | Parallelism and worker count |
| `setup.py` | The onboarding interview |

Adding a resume angle is genuinely one line:

```python
VARIANTS["resume"]["metrics_only"] = "Cut every bullet that has no number in it."
```

It enters the rotation on the next run and shows up in `jobfleet stats` once it
has enough trials.

Run the checks with `python -m pytest tests/ -q`, or `python tests/test_core.py`
if you would rather not install pytest. Twenty-one of them, and they need no
network, no browser, and no API key.

If you add anything that writes to sqlite, note that workers share one
connection: route the write through `db.write()` so the lock applies. And be
careful with `**kwargs` splats — `db.log()` and `db.record_application()` take
positional-only leading parameters precisely because callers splat dicts that
carry their own `job_id` and `status` keys.

---

## Every command

```
  Getting started
    jobfleet setup                  build your profile from your resume
    jobfleet enrich                 read your GitHub/portfolio into your profile
    jobfleet doctor                 check the install, with fixes for what's missing
    jobfleet login                  sign into the sites that need it, once

  The loop
    jobfleet run [--dry]            find, apply, reach -- everything
    jobfleet find                   search for jobs and score them
    jobfleet apply [--dry]          fill and submit applications
    jobfleet reach                  find people and draft emails to them
    jobfleet followup [--after 5]   second touch on sent email that got no reply
    jobfleet watch [--every 6h]     keep running, in this terminal
    jobfleet schedule [--every 6]   keep running, without this terminal

  Seeing and steering
    jobfleet dash                   the control panel, with the stop button
    jobfleet stats [--json]         what is working
    jobfleet export [--to file]     everything as a CSV
    jobfleet mark <job-id> <outcome>  sent | reply | interview | offer | rejection
    jobfleet board push|pull|status  sync the shared job board
    jobfleet stop | resume          the kill switch
```

Environment variables, all optional:

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Your key. An `ant auth login` profile works too. |
| `JOBFLEET_PROFILE` | — | Which profile to use, instead of `--profile` every time |
| `JOBFLEET_MAX_SPEND` | `10.0` | Hard dollar ceiling per run. `0` disables. |
| `JOBFLEET_WORKERS` | `6` | Parallel workers |
| `JOBFLEET_BOARD` | — | Path to the shared board file |
| `JOBFLEET_HOME` | `~/.jobfleet` | Where data, screenshots, and drafts live |

---

MIT licensed. Built with [Claude Code](https://claude.com/claude-code).
