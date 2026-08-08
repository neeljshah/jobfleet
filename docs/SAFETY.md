# Limits, and the reasoning behind them

Every constraint here exists because removing it causes a specific, identifiable
harm. They are written down so nobody has to rediscover them, and so anyone
changing one does it knowingly.

## What it will not do

**It does not take over anyone's computer.** Each person installs their own copy,
on their own machine, and starts it themselves. There is no remote control, no
beacon, no telemetry, and no auto-start. `jobfleet schedule` exists and is
opt-in, one command, and removable with one command.

**It does not send email unless you turn that on.** Drafting is the default and
the shipped examples keep it that way. Setting `auto_send: true` in a profile
enables `jobfleet send` and the agent-mode send verb, both still capped by
`daily_draft_cap`. See [Why drafts are the default](#why-outreach-is-drafts-only).

**It does not invent facts.** Not an employer, a date, a degree, a certification,
a metric, or an email address. Every generation prompt forbids it, and the email
finder returns confidence 0 with an empty address rather than a plausible guess.

**It does not answer required questions it cannot support.** It fills everything
else, screenshots the page, and stops. This is the behaviour people most often
try to "fix"; it is the safety valve.

**It does not defeat CAPTCHAs, bot detection, or login walls.** You log in once,
by hand, and the session persists.

**It does not scrape sites that ask not to be scraped.** Discovery goes through
search; page reads go through the web-fetch tool.

## Why outreach is drafts-only

Everything up to the send button is automated: finding the person, verifying the
address, researching why them, writing the message. By default the send button
is a human's, and `auto_send: true` is what changes that.

Two reasons it is the default, both concrete.

**Deliverability.** Auto-blasting cold email at volume gets a personal domain
into spam filters within about a week. After that, every message that person
sends — including replies to recruiters who asked for them — lands in junk. The
failure is silent and is not recoverable inside the timeframe of a job search.

**Attribution.** One bad generated paragraph reaches a real hiring manager with
the user's real name on it. There is no undo. One second of human review is a
very small price.

Applications auto-submit and email does not, and the asymmetry is deliberate: a
weak application is discarded by a stranger and costs the applicant a slot. A bad
email costs them a reputation.

## Why applications do auto-submit

Because the user asked for it, knowing the tradeoff, and because the cost of a
weak application is bounded. It is `auto_submit` in the profile and can be turned
off per person. The hard floor underneath it — required questions that cannot be
answered honestly stop the submission — is not configurable, and should not be.

## Rate limiting and volume

| Limit | Default | Why |
|---|---|---|
| `daily_apply_cap` | 40 | Beyond this you are not being selective |
| `daily_draft_cap` | 25 | Deliverability; volume sending is what gets filtered |
| Per company per day | 3 | Five applications to one company in an hour reads as a bot, because it is |
| Follow-ups per thread | 1 | A third unanswered email is a spam complaint waiting to happen |
| Spend per run | $10 | Nobody should learn the cost of a runaway loop from their statement |
| Parallel workers | 6 | Comfortably under a personal key's rate limits |

The first four are raisable in config and should be raised carefully. The spend
ceiling is raisable too (`JOBFLEET_MAX_SPEND`) but should not be removed from the
code.

## Terms of service

Some job boards restrict automated applications in their terms. That is between
the user and the board — check it, and set `auto_submit: false` for sites where
you would rather review first. Some regulated professions have their own rules
about attestations and credential submission; in licensed fields,
`auto_submit: false` is the sane default.

Nothing here evades a technical control that a site put in place. If a site
blocks automation, it stays blocked.

## Data

Everything is local, under `~/.jobfleet/`: the database, cached model responses,
tailored resumes, screenshots, drafts, and the Chrome profile. Nothing is sent
anywhere except to the Anthropic API (the model calls) and to the sites the
person is applying to.

`profiles/*.yaml` is gitignored except the examples. So are `credentials.json`,
`gmail_token.json`, and `*.pdf`. Check before you commit anyway.

Deleting the repo folder and `~/.jobfleet` removes every trace.

## Gmail scope

The Gmail integration requests `gmail.compose` only. That scope manages drafts
**and can send them**; it cannot read your inbox, your existing mail, or your
contacts, which would need `gmail.readonly` — never requested here.

An earlier version of this document claimed the scope could not send. That was
wrong, and the distinction matters: sending is gated by the profile's
`auto_send` flag, which is application logic, not by Google's permission model.
If you want a hard guarantee that nothing can ever send, do not connect Gmail at
all — the `.eml` fallback has no send path of any kind.

Without Gmail set up, drafts are written as `.eml` files that open in any mail
client. Nothing about outreach requires giving this system access to your inbox.

## If you are changing one of these

Fine — they are decisions, not commandments. But:

- Make it a config option rather than a code change where you can.
- Do not make the riskier behaviour the default.
- Say plainly in the commit what harm the constraint was preventing, so the next
  person knows what they are taking on.

The one that should not become configurable: **unanswerable required questions
stop a submission.** Everything else here is a default worth defending, not a
law. If you enable `auto_send`, keep the daily cap low, send from an address
whose reputation you can afford to spend, and read the first ten before you stop
reading them.
