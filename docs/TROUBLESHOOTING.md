# Troubleshooting

Start here:

```bash
jobfleet doctor
```

Every line is either `ok` or names the command that fixes it. If that does not
settle it, find your symptom below.

## Setup and install

**`jobfleet: command not found`**
The installer put it in a local venv. Either use the full path
(`./.venv/bin/jobfleet`, or `.\.venv\Scripts\jobfleet.exe` on Windows) or add
that directory to your PATH.

**`jobfleet setup` cannot read my resume**
PDFs need `pypdf`: `pip install 'jobfleet[pdf]'` (the installer does this).
`.docx` is not readable directly — save it as PDF or plain text and re-run.

**"No Anthropic API key found" but I set one**
An unset `ANTHROPIC_API_KEY` does not always mean no credentials — an
`ant auth login` profile counts too, and doctor checks both. If you set the key
in one terminal, open a new one, or `setx` it on Windows so it persists.

**"pick a profile" error**
You have zero or several profiles and none selected. Set
`JOBFLEET_PROFILE=yourname`, or pass `--profile yourname`.

## Finding jobs

**It found nothing, or almost nothing**
Nearly always `boards:` and `titles:`. The system searches where you tell it your
field posts, and every industry is different. See [INDUSTRIES.md](INDUSTRIES.md).
Second most common: `exclude:` too broad — a term like "senior" will silently
remove half your results.

**Everything scores 0.4 to 0.6**
The scorer has nothing to discriminate with. Sharper `titles:` (three specific
beats eight vague), more specific `keywords:`, and a concrete `story:`. Vague
profile in, vague scores out.

**It keeps finding the same jobs**
Working as intended — results are cached for 12 hours so a re-run is cheap.
Wait it out, or `cache.sweep()` to clear expired entries.

**Jobs from the shared board are irrelevant to me**
The board is one pool across friends in different fields. Raise `--min-score`, or
stop pulling: unset `JOBFLEET_BOARD`.

## Applying

**Applications stop at `filled` instead of `submitted`**
This is the safety valve, not a bug. Read the `detail` column in
`jobfleet dash` — it names the required question that could not be answered from
your profile. Add it to `answers:` and re-run. Do this a few times and most
applications complete untouched.

**The form filler misses fields**
Some portals render the form in an iframe or build it after a click. Run with
`headless: false` and watch. If the Apply button has unusual wording, add that
phrase to `_APPLY_WORDS` in `apply.py`.

**"no form fields found on page"**
The URL went to a listing page rather than an application form, or the posting
expired. Check the URL by hand.

**It is not logged in**
Run `jobfleet login` again. Sessions do expire. Add any site you use to
`require_login:` so it opens next time.

**Chrome does not start**
`playwright install chrome`. If you use a Chrome variant, `channel="chrome"` in
`apply.browser()` may need changing to `chromium`.

## Outreach

**No contacts found for most companies**
Expected, and the design working. The email finder needs either a published
address or a company pattern confirmed from two other real addresses. Small
companies genuinely have less public information. It returns nothing rather than
guessing, because a bounced cold email damages your sending reputation.

**Drafts go to `.eml` files instead of Gmail**
Gmail drafting needs a Desktop-app `credentials.json` in `~/.jobfleet` from
Google Cloud Console. The `.eml` files open in any mail client and work fine.

**Emails sound generic**
Almost always the `story:` paragraph. Generic in, generic out — rewrite it with
specifics and real numbers, then compare. Second cause: `effort: low` in a field
where the writing carries the application. Try `medium` or `high`.

**`jobfleet followup` says there is nothing to follow up**
Follow-ups only cover email you marked as sent. After you send from Gmail, press
**sent** in the dashboard or run `jobfleet mark <job-id> sent`.

## Cost and speed

**"spend ceiling reached"**
The guardrail, not a bug. `jobfleet stats` shows where it went. If the number
looks right for the work done, raise it: `JOBFLEET_MAX_SPEND=25`.

**More expensive than expected**
Check the cache hit rate in `jobfleet stats`. If it is near zero across repeated
runs, something in your prompts is changing between runs and busting the cache.
Otherwise, drop `effort:` to `low` and confirm `models.sort` is still Haiku —
bulk scoring on a large model is the most expensive mistake available.

**Rate-limit errors**
Lower `JOBFLEET_WORKERS` (default 6). The SDK already retries 429s with backoff,
but a small key on a busy tier can still saturate.

**A cycle takes forever**
Check that `pool.DEFAULT_WORKERS` is not 1. The browser phase is necessarily
sequential; if that is the slow part, lower `--limit`.

## The system itself

**Nothing runs at all**
The kill switch. `jobfleet doctor` shows it on the last lines; `jobfleet resume`
clears it. A scheduled run also exits immediately while it is set — by design.

**Scheduled runs are not happening**
`jobfleet doctor` shows whether a schedule is installed. On macOS check
`~/.jobfleet/schedule.log`. On Windows, Task Scheduler shows the last run result.
Remember the schedule uses whatever profile it was installed with.

**"database is locked"**
Two jobfleet processes at once, usually a `watch` and a scheduled run. Pick one.

**I want it all gone**
```bash
jobfleet schedule --remove
jobfleet stop
```
Then delete the repo folder and `~/.jobfleet`. Nothing is left anywhere else.

## Reporting something

If you have found a real bug, the useful things to include:

```bash
jobfleet doctor
sqlite3 ~/.jobfleet/jobfleet.db \
  "SELECT kind, payload FROM events ORDER BY id DESC LIMIT 20;"
```

Scrub anything personal from the output first — event payloads can contain
company names and contact details.
