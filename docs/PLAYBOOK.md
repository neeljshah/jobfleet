# The playbook

The software is the easy part. This is how to actually run a search with it.

## The shape of a good search

Volume is not the constraint. Most people can send 200 applications and hear
nothing, because the applications were interchangeable. What moves a search is
**a smaller number of well-matched applications, each paired with a message to a
real person.**

jobfleet is built around that ratio: it will happily find you forty postings and
then spend most of its effort on the twenty worth applying to and the ten worth
writing to a human about.

## Week one: get the inputs right

Do not optimize the loop yet. Spend the first week on the three inputs that
everything else is derived from.

**Day 1.** Install, run `jobfleet setup` and `jobfleet enrich`, then
`jobfleet run --dry`. Read five drafted emails and open five screenshots. You
are judging one thing: does this sound like a person who could do the job?

**Day 2.** Rewrite `story:` based on what you saw. This is the highest-leverage
hour of the whole search. If the emails were generic, your story was generic.
Add the numbers. Add what actually broke and what you did about it.

**Day 3.** Fix `titles:` and `boards:`. Ask two people in your field where they
actually look for work and put those in `boards:`. Check the scores from
`jobfleet find` — if everything is landing between 0.4 and 0.6, your profile is
too vague to discriminate and the scorer is telling you so.

**Day 4.** Fill in `answers:` properly, including every credential your field
asks about. Run `jobfleet run` for real and watch how many applications complete
versus stop at `filled`. Each one that stopped names the question it could not
answer; add those answers.

**Day 5.** Now let it run.

## Steady state

```bash
jobfleet schedule --every 6h
```

Then, daily, about ten minutes:

1. Open `jobfleet dash`.
2. Read the drafted emails. Send the ones that are good. Delete the ones that
   are not, and note *why* — that is your next profile edit.
3. Press **sent** on what you sent.
4. Deal with anything stuck at `filled`; usually it is one missing answer.

Weekly, about half an hour:

1. `jobfleet stats` — which angles are working.
2. `jobfleet followup --after 5` — second touches.
3. Reread `story:` against the roles you now want. Searches drift; profiles
   should too.

## Sending the emails well

The system drafts. You send. A few things that change the reply rate more than
any prompt tuning:

- **Send from your own address, not a new one.** A brand-new domain with no
  history is a spam signal.
- **Send during their working hours**, in their timezone. Tuesday to Thursday
  mornings do measurably better than Friday afternoon.
- **Read it out loud before sending.** If a sentence is one you would not say,
  cut it. That instinct is better than any model.
- **Send fewer, better.** The daily cap defaults to 25 for a reason. Twenty
  thoughtful emails beat a hundred sent at once, and the hundred will get you
  filtered.
- **Reply personally when someone answers.** Do not run the reply through
  anything. That conversation is now yours.

## What the numbers should look like

Rough, from ordinary searches. If yours are far off, that is diagnostic.

| Stage | Typical | If much lower |
|---|---|---|
| Postings found per cycle | 20-40 | `boards:` and `titles:` are wrong |
| Scoring above 0.55 | 30-50% of found | profile too vague, or targeting the wrong level |
| Applications completing | 70-90% of attempted | `answers:` has gaps |
| Cold emails with a findable contact | 30-60% | small companies genuinely have less public info |
| Reply rate on cold email | 5-15% | the story is generic, or you are writing to the wrong people |
| Reply to interview | 20-40% | the gap between your resume and the role is real |

The one worth acting on immediately is a low reply rate with a healthy send
volume. That is almost never a prompt problem. It is a targeting problem: you
are writing well to people who were never going to hire for that role.

## Common failure patterns

**"It found nothing."** Your field posts somewhere the searches are not looking.
Fix `boards:`. See [INDUSTRIES.md](INDUSTRIES.md).

**"Everything scores the same."** The scorer has nothing to discriminate with.
Sharper `titles:`, more specific `keywords:`, a concrete `story:`.

**"The emails sound like AI."** Almost always the `story:`. Generic in, generic
out. The other cause is `effort: low` on a field where the writing carries the
application; try `medium` or `high`.

**"Applications keep stopping."** Good — that is the safety valve doing its job
rather than guessing at your work authorization. Read the `detail` column, add
the answers.

**"I am spending too much."** `jobfleet stats` shows where it went. Drop
`effort:` to `low`, and check your cache hit rate: if it is near zero across
runs, something in your profile is changing between runs and busting the cache.

## Knowing when to stop

The system will keep applying forever. That is not always right.

Once you have live conversations, shift your time to them. Two interviews you
prepare properly beat forty more applications, and a search that is generating
conversations has already done the hard part.

`jobfleet stop` when that happens. It will be there when you want it again.
