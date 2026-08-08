# The toolkit layer

Five modules that have nothing to do with job hunting and are worth lifting into
any Claude-powered project: model routing, prompt caching, a disk cache, deep web
research, and parallelism that respects a kill switch.

```python
from jobfleet import llm, cache, search, pool
```

---

## `llm` — one call, every optimization applied

```python
reply = llm.ask(
    "Classify this posting: backend, frontend, or infra.",
    system=LONG_SHARED_PREAMBLE,       # cached; ~0.1x after the first call
    model="claude-haiku-4-5",          # routing: don't run classification on Opus
    effort="low",                      # low | medium | high | xhigh | max
    schema={"type": "object", ...},    # structured output; .json() cannot fail
    tools=[search.WEB_SEARCH],         # server-side tools, no loop to write
    ttl=3600,                          # disk-cache this response for an hour
)
reply.text            # str
reply.json()          # parsed, with fence and prose fallbacks
reply.usage.dollars   # what this specific call cost
```

### The three savings, in order of size

**1. Model routing.** The biggest lever by far, and the one people skip. Decide
per task class, not per project:

```python
MODELS = {
    "judge": "claude-opus-5",     # hard reasoning, final review
    "write": "claude-sonnet-5",   # generation
    "read":  "claude-sonnet-5",   # research, extraction
    "sort":  "claude-haiku-4-5",  # classification, scoring, dedupe
}
```

**2. Prompt caching, done correctly.** A cache breakpoint on a prefix that is too
short does nothing except charge you the write premium. The minimum differs per
model, and it is not monotonic across generations:

| Model | Minimum cacheable prefix |
|---|---|
| Claude Opus 5 | 512 tokens |
| Claude Sonnet 5, Opus 4.8 | 1024 |
| Claude Haiku 4.5 | 4096 |

`llm._build` only sets `cache_control` when the system block can actually clear
its model's floor. Verify caching is working by checking
`usage.cache_read_input_tokens` is non-zero across repeated calls — if it is
always zero, something in your prefix is changing between requests (a timestamp,
an unsorted `json.dumps`, a per-user ID).

**3. Model capability guards.** Haiku 4.5 rejects adaptive thinking and
`output_config.effort`; sending them is a 400. If you add a model, add it to
`_ADAPTIVE`, `_PRICE`, and `_CACHE_MIN_TOKENS` together.

### Spend ceiling

```python
llm.set_budget(5.00)          # or JOBFLEET_MAX_SPEND=5.00, 0 to disable
llm.check_budget()            # raises BudgetExceeded
llm.spend_report()            # calls, tokens, cache hit rate, estimated USD
```

Cache lookups happen *before* the budget check, so being at the ceiling never
blocks work the cache can already serve.

### Token counting

```python
llm.count(text, model)                 # real count from the API
llm.trim(text, max_tokens=3000)        # cut to fit, cheaply
```

Never estimate Claude tokens with `tiktoken` — it is OpenAI's tokenizer and is
off by 15-20% on prose and much more on code. `trim` settles obviously-short text
with a character bound so the common case costs no network call at all.

---

## `cache` — sqlite disk cache

```python
data = cache.memo("weather", {"city": "austin"}, fetch_it, ttl=3600)

k = cache.key("ns", payload)   # sorted-hash key; dict order does not matter
cache.get(k); cache.put(k, value, ttl=600)
cache.stats()                  # entries and hits per namespace
cache.sweep()                  # drop expired
```

One file, TTL per entry, thread-safe. Keys hash a sorted JSON dump, so
`{"a":1,"b":2}` and `{"b":2,"a":1}` are the same entry.

---

## `search` — deep web research

Runs on Anthropic's server-side `web_search` and `web_fetch` tools. No second
API key, no scraper, no browser. "Deep" means the model fans a question into
several queries, reads across results, and returns structured findings with
sources.

```python
people = search.research(
    "Who runs platform engineering at Acme?",
    schema={"type": "object", "properties": {...}},   # guaranteed shape
    effort="high",
)
facts = search.facts("What did Acme ship in 2026?")   # sourced list
text  = search.fetch("https://acme.com/careers")      # one page, cached a week
```

The research system prompt forbids unsourced claims: an empty field is a correct
answer, a plausible fabrication is not. Everything is disk-cached.

**One sharp edge:** structured outputs and the citations that web search returns
can conflict. `llm.ask` catches that specific rejection and retries with the
schema stated in the prompt instead, so a run does not die on it.

---

## `pool` — parallelism with an escape hatch

```python
results = pool.par_map(fetch_one, urls, workers=6, label="fetch")
good = pool.kept(results)     # drop the failures
```

Order is preserved so results zip back onto inputs. One item failing returns
`None` and is logged rather than killing the batch. The kill switch is checked
before every item, so a stop signal lands within one in-flight request instead
of at the end of the batch.

Default six workers (`JOBFLEET_WORKERS`), which sits under a personal API key's
rate limits.

---

## `db` — the sqlite layer, and two traps

```python
db.write(sql, args)          # every mutation; holds the lock
db.rows(sql, args)           # reads
db.field(job, "url", "")     # safe across dict and sqlite3.Row
```

**Trap one: shared connection.** Workers share one connection, and sqlite will
not serialize concurrent writes on it for you. Route writes through `db.write`.

**Trap two: `**kwargs` splats.** `db.log()` and `db.record_application()` declare
their leading parameters positional-only (`, /,`) because callers splat dicts
that carry their own `job_id`, `kind`, and `status` keys. Without that you get
`TypeError: got multiple values for argument` — and only on live paths, so
imports and CLI parsing pass clean. If you write a helper that takes `**kwargs`
from a splatted dict, do the same, and test it with the real call shape.

---

## Lifting this into another project

The five modules depend on each other and on `config` (for the kill switch and
home directory) and nothing else. Copy `config.py`, `cache.py`, `llm.py`,
`pool.py`, `db.py`, and `search.py`, delete the job-specific bits of `config`,
and you have a cost-controlled, cached, parallel Claude layer in about 700 lines.

MIT licensed. Take it.
