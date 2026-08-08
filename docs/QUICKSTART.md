# Quickstart

Ten minutes, start to finish. No programming needed.

## Before you start

You need three things:

1. **Python 3.10 or newer.** Check with `python --version`. If it is missing or
   older, get it from [python.org](https://python.org).
2. **Google Chrome.** The regular one you already have.
3. **An Anthropic API key.** Sign up at
   [console.anthropic.com](https://console.anthropic.com), add a payment method,
   and create a key. Budget about $1 to $2.50 per full cycle of ~20
   applications. There is a $10 per-run ceiling built in so a mistake cannot run
   away with your card.

## 1. Install

**Windows** — open PowerShell:

```powershell
git clone https://github.com/neeljshah/jobfleet
cd jobfleet
powershell -ExecutionPolicy Bypass -File install.ps1
```

**macOS or Linux** — open Terminal:

```bash
git clone https://github.com/neeljshah/jobfleet
cd jobfleet
bash install.sh
```

No `git`? Download the ZIP from the GitHub page, unzip it, and open a terminal
in that folder instead.

The installer asks for your API key, then runs the setup wizard.

## 2. The setup wizard

It looks in Documents, Downloads, and Desktop for your resume and offers what it
finds. Pick yours, and it reads it and fills in your profile.

Then it shows you what it read. **Correct anything wrong** — press Enter to
accept a line, or type a replacement.

Take your time on one screen in particular: the paragraph describing your
background. Everything the system writes later is built from it, and it is the
boundary the system is not allowed to cross. If it reads like a resume summary,
rewrite it. Aim for how you would describe your work to a colleague:

> Four years running the ICU night float at a 400-bed hospital. Took over the
> sepsis protocol rollout when the lead left, trained 30 nurses on it, and our
> door-to-antibiotic time went from 90 minutes to 41.

Then it asks the eight questions every application form asks: work
authorization, sponsorship, notice period, salary, relocation. **Fill all of
them in.** A blank one here becomes an application that stops halfway.

## 3. Add whatever else proves you can do the work

```bash
jobfleet enrich
```

Reads your GitHub, portfolio, publications, personal site — whatever you listed
under `sources:` — and folds real projects and credentials into your profile.
Every resume and email afterwards can draw on them.

Skip it if you have nothing public. It is a bonus, not a requirement.

## 4. Check everything is wired up

```bash
jobfleet doctor
```

Every line is either `ok` or tells you the exact command that fixes it. Get the
four **required** lines green. The optional ones can wait.

## 5. Sign in once

```bash
jobfleet login
```

Chrome opens on the sites that need an account. Log in normally, come back to
the terminal, press Enter. Those sessions persist, so you never do this again.

## 6. A dry run

```bash
jobfleet run --dry
```

This does everything — searches, scores, tailors your resume, fills every form
completely, screenshots the result, finds people, drafts emails — and **submits
nothing**.

Then look at what it did:

```bash
jobfleet dash
```

Open a couple of screenshots from `~/.jobfleet/screenshots/`. Read two or three
of the drafted emails. This is the moment to judge whether the writing sounds
like you. If it does not, the fix is almost always your `story:` paragraph, not
the code.

## 7. For real

```bash
jobfleet run
```

Now it submits. Then, as you go:

- Send the drafts you like from your Gmail drafts folder.
- Press **sent** on those rows in `jobfleet dash`.
- When a reply lands, press **reply**. When you get an interview, press
  **interview**.

That last part is not bookkeeping. It is how the system learns which resume
angle and which email opening work for *you* specifically, and it starts
favouring them.

## 8. Let it keep going

```bash
jobfleet schedule --every 6h    # hands it to your OS; no terminal needed
jobfleet followup --after 5     # second touch on email that got no reply
```

## Stopping it

```bash
jobfleet stop
```

Or the red button in `jobfleet dash`. Everything halts immediately, including
anything scheduled. `jobfleet resume` when you want it back.

To remove it entirely: `jobfleet schedule --remove`, then delete the repo folder
and `~/.jobfleet`. Nothing else is left anywhere.

## What next

- [PLAYBOOK.md](PLAYBOOK.md) — how to actually run a search with this, week by week
- [INDUSTRIES.md](INDUSTRIES.md) — tuning it for your field
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — when something looks wrong
