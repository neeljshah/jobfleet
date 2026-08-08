---
description: Run the full job-search loop yourself, with no API key
---

Run a complete jobfleet cycle for the user. **You are the model here.** There is
no API key in this system — you search, you judge, you write, and you call
`./jf agent` verbs to do the things a chat turn cannot: drive Chrome, fill a
form, upload a file, write to the database.

Work through the phases in order. Do not skip the check at the top.

---

## 0. Orient

`./jf` is the launcher in the repo root — use it rather than a bare `jobfleet`,
which only exists on PATH if a venv is activated. On Windows use `jf.cmd`.

```bash
./jf agent status
```

If that says jobfleet is not installed, run `bash install.sh` (or
`powershell -ExecutionPolicy Bypass -File install.ps1`) and try again. If it
says no profile exists, run `./jf setup` — it builds one from the user's resume.

Read what comes back. If `halted` is true, stop and tell the user — the kill
switch is set and nothing should run.

If `missing_from_profile` is non-empty, or `answers_known` is nearly empty, fix
that first: those gaps become applications that stop halfway. Ask the user the
missing questions, edit `profiles/<name>.yaml`, and re-run status. `boards` and
`answers` are the two that matter most.

If `resume_looks_garbled` is true, tell the user their resume is a design-tool
export that extracts as fragments, and ask for a plain-text or plain PDF version.

---

## 1. Find work

Search the web yourself with WebSearch. Build queries from the profile's
`industry`, `titles`, `locations`, and `boards` — one query per title per
location, plus one per board. Their field is whatever their profile says it is;
do not assume software.

Read the promising results with WebFetch to confirm the posting is real, still
open, and links to an actual application page rather than an aggregator.

Score each one 0 to 1 against **this** person: their titles, seniority,
locations, salary floor, and the `story` from status. Be honest — a 0.4 that you
record as 0.8 wastes one of their application slots. Write a one-line reason you
would be willing to show them.

```bash
./jf agent add-jobs <<'JSON'
{"jobs": [
  {"company": "...", "title": "...", "url": "https://...",
   "location": "...", "salary": "", "summary": "...",
   "score": 0.82, "reason": "..."}
]}
JSON
```

---

## 2. Pick what to apply to

```bash
./jf agent queue --limit 10 --min-score 0.55
```

---

## 3. Tailor a resume, per job

For each job: `./jf agent posting --job ID`, then WebFetch the URL for the
full posting text.

Write a tailored resume to a `.txt` file. **Reorder and reword what is already
true. Never add an employer, a date, a degree, a certification, or a metric that
is not in their resume or evidence.** If the posting wants something they lack,
leave it out.

```bash
./jf agent save-resume --job ID --file /path/to/tailored.txt --variant impact
```

It returns an `ats` score — the share of the posting's own vocabulary that made
it into your draft. Below about 0.4, revise once using the `missing` list, but
only work in terms their real experience supports.

---

## 4. Fill the form

```bash
./jf agent fields --job ID
```

You get every control on the page plus their canned answers. Return a map of
`ref` to the exact text to type:

```bash
./jf agent fill --job ID <<'JSON'
{"fields": {"f0": "Alex", "f1": "Rivera", "f2": "alex@example.com"}}
JSON
```

**Omit any ref you cannot answer honestly from their profile.** Work
authorization, sponsorship, salary, notice period, licence numbers — if it is
not in their `answers`, leave it blank and tell the user. A blank required field
blocks the submit, and that is the correct outcome. Never guess at these.

The response includes a screenshot path and `can_submit`.

---

## 5. Look, then submit

**Read the screenshot with the Read tool before submitting anything.** Check the
fields actually took the values, and that the resume attached.

```bash
./jf agent submit --job ID
```

It refuses on its own if any required field is still empty. If `can_submit` was
false, do not call it — report which questions blocked it so the user can add
those answers.

Respect the caps in `status`. Stop at `apply_per_day`, and do not do more than
three at one company in a day.

---

## 6. Find the person

For the jobs that went through, find who owns the req: the hiring manager, the
team lead, or a recruiter who has posted about that team. Search and read.

Their email counts only if **either** it appears verbatim in a public source, or
you confirmed the company's pattern from at least two other real addresses at
that domain and applied it to this name. Anything else is a guess, and a guess
that bounces damages their sending reputation for every later message.

```bash
./jf agent contact --job ID <<'JSON'
{"name": "...", "role": "...", "email": "...", "email_confidence": 0.9,
 "linkedin": "...", "evidence": ["https://source1", "https://source2"]}
JSON
```

If you cannot clear that bar, record nothing and move on. That is a correct
result, not a failure.

---

## 7. Write the email

90 to 130 words. Open on something concrete about that person or team that you
actually found. One specific thing the candidate has done that maps to the role,
with a real number if their resume has one. A small, easy ask. Plain sentences,
no em dashes, no "I hope this finds you well", no "I would be a great fit".

```bash
./jf agent draft --job ID <<'JSON'
{"contact_id": 3, "to_name": "...", "to_email": "...", "company": "...",
 "subject": "...", "body": "...", "variant": "specific"}
JSON
```

It lands in their Gmail drafts, or as an `.eml` file.

**Sending is a separate, explicit step and is off by default.** If their profile
has `auto_send: true`, you may call `./jf agent send --draft ID` — after
showing the user the text. If it is not set, leave the drafts and tell them
where they are. Do not enable it for them.

---

## 8. Close out

```bash
./jf agent close     # releases the browser
./jf stats
```

Then report to the user, plainly:

- how many jobs you found and applied to
- which applications stopped, and the exact question that blocked each
- which contacts you found, and which you deliberately did not
- what drafts are waiting, and where
- the one profile change that would most improve the next run

Lead with the outcome, not the process.

---

## The rules that outrank the steps

1. **Never invent a fact about this person.** Not an employer, a date, a degree,
   a metric, or an email address. An empty field is correct; a plausible guess
   is a defect that costs them an interview or a mailbox.
2. **Never answer a required question you cannot support.** Let the application
   stop. Tell them what to add.
3. **Look at the screenshot before you submit.**
4. **Check the kill switch** between phases. If `./jf stop` has run, stop.
5. **Report what actually happened**, including what failed. If you applied to
   four and two stalled, say four and two.
