# Agent mode — no API key

The normal path has Python calling the Anthropic API, which needs a key.
**Agent mode inverts that: Claude Code is the model, and jobfleet is its hands.**

Claude Code is already authenticated through your subscription and can already
search the web and read pages. What it cannot do from a chat turn is drive a
browser, type into a form, attach a file, or keep a database. So it does the
thinking and calls `./jf agent` verbs for the rest.

No API key anywhere in the system.

## Using it

```bash
git clone https://github.com/neeljshah/jobfleet
cd jobfleet
bash install.sh          # or: powershell -ExecutionPolicy Bypass -File install.ps1
```

Then open the repo in Claude Code and type:

```
/jobfleet
```

**Commands go through `./jf`** (or `jf.cmd` on Windows), the launcher in the repo
root. A bare `jobfleet` only resolves when a venv is activated, which is not the
state an agent's shell is in.

That loads the runbook in `.claude/commands/jobfleet.md` and Claude works
through the whole cycle: search, score, tailor, fill, look at the screenshot,
submit, find the person, draft the email.

Or just tell it what you want — "find me data analyst roles in Chicago and apply
to the good ones" — and it will pick up the same tools from
[CLAUDE.md](../CLAUDE.md).

## Which mode should you use

| | API-key mode | Agent mode |
|---|---|---|
| Needs an API key | yes | no |
| Runs unattended on a schedule | yes | no — it needs a Claude Code session |
| Cost | metered per token, ~$1-2.50 a cycle | your existing subscription |
| Judgment quality | good, and consistent | better, and it can course-correct mid-run |
| Handles a weird portal | follows its rules | notices and adapts |
| Best for | volume, overnight, hands-off | the first cycles, hard applications, tuning |

They share one database, one profile, and one set of screenshots, so you can
move between them freely. A sensible pattern is agent mode until the profile is
tuned and you trust the output, then a key for the unattended grind.

## The verbs

Every one takes and returns JSON on stdout.

| Verb | Does |
|---|---|
| `agent status` | profile, counts, caps, what is missing, kill-switch state |
| `agent add-jobs` | record postings found by searching (stdin) |
| `agent queue` | what to apply to next |
| `agent posting --job ID` | url and what is known about one job |
| `agent save-resume --job ID --file f.txt` | record a tailored resume, returns its ATS score |
| `agent fields --job ID` | open the form in Chrome, list every control |
| `agent fill --job ID` | type a `{ref: value}` map, upload, screenshot (stdin) |
| `agent submit --job ID` | press submit — refuses if required fields are blank |
| `agent contact --job ID` | record a person and their verified email (stdin) |
| `agent draft --job ID` | file an email draft (stdin) |
| `agent send --draft ID` | send it, if `auto_send` is on |
| `agent close` | release the browser |

### Worked example

```bash
./jf agent status

./jf agent add-jobs <<'JSON'
{"jobs": [{"company": "Acme", "title": "Data Analyst",
           "url": "https://boards.greenhouse.io/acme/jobs/123",
           "location": "Chicago, IL", "score": 0.78,
           "reason": "SQL and dashboards, junior-friendly"}]}
JSON

./jf agent queue --limit 5 --min-score 0.55
./jf agent fields --job a1b2c3

./jf agent fill --job a1b2c3 --file ~/tailored.pdf <<'JSON'
{"fields": {"f0": "Alex", "f1": "Rivera", "f2": "alex@example.com"}}
JSON
# -> screenshot path, can_submit, unanswered_required

./jf agent submit --job a1b2c3
```

## Two things the design guarantees

**`fill` and `submit` are separate on purpose.** The agent should read the
screenshot before pressing anything. `fill` returns `can_submit` and the exact
list of required questions that are still blank.

**`submit` refuses on its own.** It re-scrapes the live form and will not press
the button while any required field is empty, no matter what the agent asks for.
Because each CLI call is its own process, `submit` reopens the page and replays
the mapping `fill` saved — so the two-step review flow works across separate
invocations rather than silently submitting a blank form.

## What stays true in agent mode

Identical to API-key mode:

- Never invent an employer, date, degree, metric, or email address.
- A required question that cannot be answered honestly blocks the submit.
- Sending is off unless `auto_send: true`.
- The kill switch (`./jf stop`) halts everything.
- Daily caps and the three-per-company throttle apply.

The runbook states all of these to the agent directly, and the `submit` verb
enforces the important one in code rather than trusting the prompt.
