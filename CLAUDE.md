# CLAUDE.md — working on jobfleet

You are working in **jobfleet**, a system that runs one person's job search: it
finds openings, tailors their resume, applies in Chrome, finds the specific human
to contact, and drafts outreach.

Two very different jobs bring you here. Work out which one you are doing before
you touch anything.

| If the user is… | You are doing | Start at |
|---|---|---|
| Setting this up for themselves, or asking it to find them work | **Operating** it | [Operating](#operating-it-for-someone) |
| Asking you to change, extend, or debug the code | **Developing** it | [Developing](#developing-it) |

If it is genuinely unclear, ask once. "Help me get a job" is operating. "Add
support for X" is developing.

**No API key set?** Then you are the model. Run `/jobfleet`, or follow
`.claude/commands/jobfleet.md` directly: you search, judge, and write, and the
`jobfleet agent` verbs drive Chrome, fill forms, and keep the database. Full
tool surface in [docs/AGENT-MODE.md](docs/AGENT-MODE.md). Everything below still
applies — especially the rule immediately after this.

---

## The one rule that outranks everything

**Never invent a fact about the person.** Not an employer, a date, a degree, a
certification, a metric, a job title, or an email address. Every generation
prompt in this repo enforces this, and the design assumes you will too.

The reason is not squeamishness. A resume that wins an interview on a fabricated
line loses it in the first ten minutes, and a fabricated email address bounces
into a spam trap and damages the sender's domain for every later message. An
empty field is a correct answer. A plausible guess is a defect.

The corollary, which matters just as much: when the system cannot answer a
*required* application question from the person's profile, it stops and leaves
the application for a human. Do not "fix" that by making it guess. If you find
yourself adding a fallback that fills in a work-authorization answer, stop.

---

## Operating it for someone

Your goal is a working system tuned to **this person, in their industry** — not
a generic setup. Nothing in the codebase assumes software; if you find something
that does, that is a bug worth fixing (see [Developing](#developing-it)).

### 1. Get them running

```bash
jobfleet doctor          # what is missing, with the fix for each line
jobfleet setup           # builds their profile from their resume
jobfleet enrich          # folds in GitHub / portfolio / publications
jobfleet login           # they sign in once; sessions persist
jobfleet run --dry       # a full cycle that submits nothing
```

`setup` handles the mechanical extraction. Your value is everything after it.

### 2. Interview them about what setup cannot know

Read their profile at `profiles/<name>.yaml`, then ask about the gaps. These are
the questions that actually change results:

- **What do you want that your resume does not say?** People's next role is
  usually a step sideways from their last one, and the resume only describes the
  last one. `titles:` should be where they are going.
- **What would make you turn a job down?** Goes in `exclude:`. Vague profiles
  produce vague scoring, and every bad match wastes a real application slot.
- **Where does your field actually post?** This is the single highest-leverage
  question and the one people never think to answer. Nursing does not hire
  through the same channels as advertising. Put them in `boards:` — see
  [docs/INDUSTRIES.md](docs/INDUSTRIES.md) for what each field uses.
- **What proves you can do the work, besides the resume?** GitHub, a portfolio,
  publications, a licence number, a Behance, a clinic bio, a shipped product.
  Those go in `sources:`, and `jobfleet enrich` reads them.
- **The eight form questions.** Sponsorship, authorization, notice period,
  salary, relocation. Every blank one here is an application that stops halfway.

### 3. Write the `story:` with them, not for them

This paragraph is the factual boundary for everything the system writes. It is
worth more than any other tuning you can do.

Bad, and typical of what people write about themselves:

> Experienced professional with a passion for excellence and a proven track
> record of delivering results in fast-paced environments.

Good:

> Four years running the ICU night float at a 400-bed hospital. Took over the
> sepsis protocol rollout when the lead left, trained 30 nurses on it, and our
> door-to-antibiotic time went from 90 minutes to 41. I want a role where I am
> teaching, not just covering shifts.

Push for the second. Ask what they actually did last month, what broke, what
they fixed, what a number attached to it was. The difference between those two
paragraphs is the difference between a generic email and one that gets answered.

### 4. Tune from evidence, not vibes

After a few cycles there is real data. Use it.

```bash
jobfleet stats           # which resume angle and email angle get replies
jobfleet export          # the whole search as a CSV, if you want to look closer
```

Read the events table for what is actually going wrong:

```bash
sqlite3 ~/.jobfleet/jobfleet.db \
  "SELECT kind, COUNT(*) FROM events GROUP BY kind ORDER BY 2 DESC;"
```

Diagnoses worth knowing:

| Symptom | Look at | Usually means |
|---|---|---|
| Applications stuck at `filled` | the `detail` column | a required question their `answers:` does not cover |
| Scores all clustered 0.4-0.6 | `titles:`, `keywords:` | the profile is too vague to discriminate |
| Few jobs found | `boards:`, `titles:` | searching the wrong channels for this field |
| Contacts dropped | `contact_dropped` events | the evidence bar is working; the email genuinely wasn't findable |
| `ats` scores low | the `missing` list | their resume and their target roles have drifted apart |
| Cost higher than expected | `jobfleet stats` | `effort:` too high, or the cache is cold |

Change **one thing at a time** and run again. Everything is cached, so a re-run
after a profile tweak is cheap.

### 5. Things not to do while operating

- Do not turn `auto_submit` on for someone without telling them what it means.
- Do not raise `daily_apply_cap` into the hundreds. Volume is not the constraint;
  match quality is, and the per-company throttle exists for a reason.
- Do not add a way to auto-send email. See [Why drafts](#why-outreach-is-drafts-only).
- Do not put their API key, resume, or profile anywhere in the repo. `profiles/`
  is gitignored except the examples, and it stays that way.

---

## Developing it

### Read these first

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — module map and data flow
- [docs/TOOLKIT.md](docs/TOOLKIT.md) — the llm/cache/search layer
- [docs/SAFETY.md](docs/SAFETY.md) — the constraints, and why each exists

### House style

Match what is there. Specifically:

- **Small modules, one job each.** Nothing over ~300 lines. If a file is growing
  past that, it is two files.
- **Comments explain why, not what.** The existing comments are load-bearing —
  they record decisions someone would otherwise undo. Keep that bar; do not add
  narration of what the next line does.
- **No new dependencies for what a few lines can do.** Everything optional
  (`pypdf`, `reportlab`, Gmail) degrades gracefully when absent, and that
  property is not negotiable.
- **Prose in prompts, not bullet walls.** The system prompts here are written as
  sentences with reasons attached, because that is what the model follows best.

### The five things that will bite you

**1. `**kwargs` splats collide with positional parameters.** `db.log()` and
`db.record_application()` take positional-only leading parameters (`, /,`)
because callers splat result dicts carrying their own `job_id`, `kind`, and
`status` keys. Without that you get `TypeError: got multiple values for argument`
— and only on live paths, so import checks and CLI parse checks pass clean. If
you add a helper that takes `**kwargs` from a splatted dict, make its named
parameters positional-only and test it with the exact call shape production uses.

**2. Jobs are sometimes dicts and sometimes sqlite Rows.** A dict raises
`KeyError` for a missing key; a Row raises `IndexError`. Use `db.field(job, key)`
rather than `job["key"]` for anything that is not guaranteed present in both.

**3. Workers share one sqlite connection.** Route every write through
`db.write()` or `cache.put()`, both of which hold a lock. A raw
`conn().execute()` from a worker thread will interleave.

**4. Model capability differs by model.** Haiku rejects adaptive thinking and
`output_config.effort`; sending them is a 400. `llm._build` guards this — if you
add a model to the routing table, add it to `_ADAPTIVE`, `_PRICE`, and
`_CACHE_MIN_TOKENS` too. Prompt caching below the per-model minimum silently does
nothing while still charging the write premium.

**5. The kill switch must stay honest.** `config.check_stop()` is called before
every model call and before every parallel item. Anything long-running you add
must check it too, or `jobfleet stop` stops meaning what it says.

### Testing

```bash
python tests/test_core.py          # no pytest needed
python -m pytest tests/ -q
```

Tests must run with **no network, no browser, and no API key**. That is why they
are worth running. When you add logic, add a check that fails if the logic
breaks — and use the real call shape, not a convenient one. The two runtime bugs
this repo has had both passed a simpler test.

Before pushing, at minimum:

```bash
python tests/test_core.py
PYTHONPATH=. python -c "import importlib; [importlib.import_module('jobfleet.'+m) for m in \
  ['config','cache','llm','db','search','discover','board','resume','answers','people', \
   'outreach','analytics','apply','dashboard','cli','pool','ats','setup','schedule','sources']]"
grep -rInE "sk-ant|ghp_|AKIA[0-9A-Z]{16}" --include=*.py --include=*.md .
```

### Extending it well

| Want to | Do this |
|---|---|
| Add a resume or email angle | One line in `analytics.VARIANTS`. It enters the rotation automatically. |
| Support a new industry | Usually nothing in code — a profile with the right `boards:` and `titles:`. See [docs/INDUSTRIES.md](docs/INDUSTRIES.md). If you *must* special-case, ask why the generic path failed first. |
| Handle a portal the filler misses | Extend `_APPLY_WORDS` / `_SUBMIT_WORDS` in `apply.py`, or the `_SCRAPE` selector. Resist writing a per-portal adapter; the generic path covers the long tail. |
| Add a new evidence source | A reader in `sources.py`. GitHub has a structured API so it gets a dedicated one; everything else goes through `sources.page()`. |
| Make something cheaper | Route it to a smaller model in `Profile.model_for`, or cache it. Check `jobfleet stats` before and after — guessing at optimizations is how you make things slower. |
| Make something faster | `pool.par_map`, if the items are genuinely independent. Browser work is not; it is one window. |

### What not to build

Requests that sound reasonable and are not:

- **Making auto-send the default.** It exists behind `auto_send: true` because
  users asked for it. Leave it off in the shipped examples, and do not enable it
  in someone's profile for them.
- **CAPTCHA solving, bot-detection evasion, or login automation.** Out of scope.
  The person logs in once, by hand.
- **Scraping sites that block scrapers.** Discovery goes through search and the
  web-fetch tool for exactly this reason.
- **A server, an account system, or a hosted component.** The shared board is a
  JSON file in a synced folder precisely so there is nothing to run. Keep it that
  way; it is why anyone can adopt this in five minutes.
- **Removing the spend ceiling or the caps.** They can be raised in config. They
  should not be removable in code.

---

## Why outreach is drafts-only

This comes up every time someone reads the code, so here is the reasoning once.

Everything up to the send button is automated: finding the person, verifying
their address, researching why them, writing the email. The send button is a
human's.

Auto-blasting cold email at volume is how a personal domain lands in spam filters
inside a week — and after that every message that person sends, including ones to
recruiters who asked for them, goes to junk. The failure is silent and it is not
recoverable in the timeframe of a job search.

The second reason is that one bad generated paragraph reaches a real hiring
manager with the user's real name on it. One second of human review is a
genuinely small cost against that.

Applications are different and do auto-submit, because a weak application is
discarded by a stranger and costs the applicant nothing but a slot. That
asymmetry is the whole design.

---

## Where things live

```
jobfleet/
  config.py      profile loading, model routing, kill switch
  llm.py         model routing, prompt caching, spend ceiling, token accounting
  cache.py       sqlite disk cache with TTLs
  search.py      deep web research, structured and sourced
  pool.py        parallelism that respects the kill switch
  db.py          sqlite store, and db.write / db.field
  sources.py     GitHub, portfolio, publications -> evidence brief
  discover.py    find and score openings (industry-agnostic)
  ats.py         free keyword-coverage gate on tailored resumes
  resume.py      tailoring
  answers.py     application questions, canned first then model
  apply.py       Chrome automation
  people.py      who owns the req, and their email
  outreach.py    cold email and follow-ups, drafted
  board.py       shared job pool across friends
  analytics.py   A/B over angles, outcomes, CSV export
  dashboard.py   local control panel
  schedule.py    OS-level scheduling
  setup.py       the onboarding interview
  cli.py         commands

docs/            the detail: architecture, industries, playbook, safety, toolkit
profiles/        one YAML per person (gitignored except examples)
tests/           offline checks
```

Data lives in `~/.jobfleet/`: the database, cached responses, tailored resumes,
screenshots, drafts, and the Chrome profile. Deleting that directory and the repo
removes every trace of the system.
