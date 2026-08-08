"""jobfleet command line.

  Getting started
    jobfleet setup                  build your profile from your resume
    jobfleet doctor                 check the install, with fixes for what's missing
    jobfleet login                  sign into the sites that need it, once

  The loop
    jobfleet run [--dry]            find, apply, reach -- everything
    jobfleet find                   search for jobs and score them
    jobfleet apply [--dry]          fill and submit applications
    jobfleet reach                  find people and draft emails to them
    jobfleet followup               second touch on sent email that got no reply
    jobfleet watch [--every 6h]     keep running, in this terminal
    jobfleet schedule [--every 6h]  keep running, without this terminal

  Seeing and steering
    jobfleet dash                   the control panel, with the stop button
    jobfleet stats                  what is working
    jobfleet export                 everything as a CSV
    jobfleet mark <job-id> <outcome>  record sent/reply/interview/offer
    jobfleet board push|pull        sync the shared job board
    jobfleet stop | resume          the kill switch
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time


def _preflight() -> None:
    """Turn a missing dependency into one actionable line instead of a traceback.

    Runs before the package imports below, because those are what fail on a
    fresh clone whose installer has not run yet -- and a stack trace there reads
    as "this project is broken" rather than "you have not installed it".
    """
    missing = [name for module, name in (("yaml", "pyyaml"), ("playwright", "playwright"))
               if not __import__("importlib.util", fromlist=["util"]).find_spec(module)]
    if missing:
        windows = os.name == "nt"
        script = ("powershell -ExecutionPolicy Bypass -File install.ps1" if windows
                  else "bash install.sh")
        raise SystemExit(
            f"jobfleet is not installed yet (missing: {', '.join(missing)}).\n\n"
            f"From the repo directory run:\n    {script}\n\n"
            f"or install into the current Python:\n"
            f"    pip install -e \".[all]\" && playwright install chrome"
        )


_preflight()

from . import analytics, apply, board, cache, config, db, discover, llm, outreach, people, pool  # noqa: E402


def _p(args) -> config.Profile:
    try:
        return config.load(args.profile)
    except SystemExit as exc:
        if "pick a profile" in str(exc) or "no profile at" in str(exc):
            raise SystemExit(f"{exc}\n\nNo profile yet? Run:  jobfleet setup") from None
        raise


def cmd_setup(args) -> int:
    from . import setup

    return setup.run(args.profile or "")


def cmd_doctor(args) -> int:
    p = None
    try:
        p = _p(args)
    except SystemExit:
        pass  # reported as a MISSING row below

    required = [
        ("anthropic key", llm.have_credentials(),
         "get one at console.anthropic.com, then set ANTHROPIC_API_KEY"),
        ("profile", p is not None, "run:  jobfleet setup"),
        ("resume", bool(p and p.resume_text),
         "set resume_path in your profile (install pypdf if it is a PDF)"),
        ("chrome driver", _has("playwright"), "run:  playwright install chrome"),
    ]
    optional = [
        ("pdf resumes", _has("pypdf") and _has("reportlab"), "pip install 'jobfleet[pdf]'"),
        ("gmail drafts", outreach.gmail_ready(),
         "put a Desktop-app credentials.json in ~/.jobfleet (otherwise drafts are .eml files)"),
        ("shared board", board.summary().get("enabled", False),
         "set JOBFLEET_BOARD to a synced folder to share finds with friends"),
        ("scheduled runs", _scheduled(), "run:  jobfleet schedule --every 6h"),
    ]

    print("\n  required")
    for name, ok, hint in required:
        print(f"    {name:<16}{'ok' if ok else 'MISSING':<9}{'' if ok else hint}")
    print("\n  optional")
    for name, ok, hint in optional:
        print(f"    {name:<16}{'on' if ok else 'off':<9}{'' if ok else hint}")

    print(f"\n  {'kill switch':<17}{'SET -- nothing runs until `jobfleet resume`' if config.stopped() else 'clear'}")
    print(f"  {'spend ceiling':<17}${llm._budget:.2f} per run        (JOBFLEET_MAX_SPEND)")
    print(f"  {'parallel workers':<17}{pool.DEFAULT_WORKERS}                  (JOBFLEET_WORKERS)")
    print(f"  {'data':<17}{config.home()}")

    if p:
        print(f"\n  profile '{p.name}': {len(p.titles)} target titles, "
              f"{len(p.answers)} canned answers, auto_submit={p.auto_submit}")
        if p.resume_text and config.looks_garbled(p.resume_text):
            print("  WARNING: your resume extracts as fragments. If it was built in "
                  "Canva or\n           Figma, export a plain-text version -- the model "
                  "reads what we extract,\n           not what you see.")
        thin = [n for n, v in (("titles", p.titles), ("keywords", p.keywords),
                               ("story", p.story), ("answers", p.answers)) if not v]
        if thin:
            print(f"  worth filling in: {', '.join(thin)}")

    missing = [n for n, ok, _ in required if not ok]
    if missing:
        print(f"\n  not ready yet: {', '.join(missing)}")
        return 1
    print("\n  ready. next:  jobfleet login    then    jobfleet run --dry")
    return 0


def _scheduled() -> bool:
    from . import schedule

    return schedule.status() == "scheduled"


def _has(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def cmd_login(args) -> int:
    apply.login(_p(args))
    return 0


def cmd_enrich(args) -> int:
    from . import sources

    p = _p(args)
    urls = list(p.sources) + [v for v in p.links.values() if v]
    if not urls:
        print("no sources to read. Add them to your profile:")
        print("  sources:\n    - https://github.com/you\n    - https://your-portfolio.com")
        return 1
    print(f"reading {len(urls)} sources...")
    gathered = sources.gather(p)
    for url, data in gathered.items():
        if isinstance(data, dict) and data.get("projects"):
            print(f"  {url}  ->  {len(data['projects'])} projects, {', '.join(data['languages'][:4])}")
        elif isinstance(data, dict) and data.get("error"):
            print(f"  {url}  ->  unreadable ({data['error']})")
        else:
            print(f"  {url}  ->  {len(str(data)):,} characters")

    text = sources.brief(p, gathered)
    if not text:
        print("nothing usable came back")
        return 1
    print("\n" + text + "\n")
    where = sources.write_back(p, text)
    print(f"saved to {where or 'nowhere -- could not find your profile file'}")
    print("Every resume, email, and form answer now draws on this too.")
    return 0


def cmd_find(args) -> int:
    p = _p(args)
    board.pull(p)
    jobs = discover.sweep(p, limit=args.limit)
    for j in jobs[:20]:
        print(f"  {j['score']:.2f}  {j['company'][:28]:<30} {j['title'][:44]:<46} {j['reason'][:60]}")
    print(f"\n{len(jobs)} jobs stored.")
    board.push(p)
    return 0


def cmd_apply(args) -> int:
    p = _p(args)
    if args.dry:
        p.auto_submit = False
    jobs = [j for j in db.unapplied(p.name, limit=args.limit, min_score=args.min_score)
            if board.claim(p, j["id"])]
    if not jobs:
        print("nothing to apply to -- run `jobfleet find` first")
        return 0
    print(f"applying to {len(jobs)} jobs (auto_submit={p.auto_submit})")
    for r in apply.run(p, jobs):
        print(f"  {r['status']:<10} {r.get('detail','')[:80]}")
    return 0


def cmd_reach(args) -> int:
    p = _p(args)
    rows = db.rows(
        "SELECT j.* FROM jobs j JOIN applications a ON a.job_id=j.id "
        "WHERE a.profile=? AND a.status IN ('submitted','filled') "
        "AND j.id NOT IN (SELECT job_id FROM drafts WHERE profile=?) "
        "ORDER BY j.score DESC LIMIT ?",
        (p.name, p.name, args.limit),
    )
    if not rows:
        print("no applied-to jobs without outreach yet -- run `jobfleet apply` first")
        return 0

    print(f"researching {len(rows)} companies in parallel...")
    # Finding people is the slowest step in a cycle and each company is
    # independent, so this is where parallelism pays most.
    found = pool.par_map(lambda job: (job, people.prospect(p, job)), rows, label="prospect")

    drafted = 0
    for pair in pool.kept(found):
        job, contacts = pair
        for contact in contacts:
            out = outreach.draft(p, contact, job)
            drafted += out["status"] == "drafted"
            print(f"  {out['status']:<9} {contact['name']} <{contact['email']}> "
                  f"({contact['email_confidence']:.2f})  {out.get('subject','')[:50]}")
    if not drafted:
        print("  no contacts cleared the evidence bar -- no email was invented for them")
        return 0
    print(f"\n{drafted} drafts in {outreach.drafts_folder(p)} or your Gmail drafts. You send them.")
    print("After you send, run:  jobfleet mark <job-id> sent")
    return 0


def cmd_followup(args) -> int:
    p = _p(args)
    pending = outreach.pending_followups(p, days=args.after)
    if not pending:
        print(f"nothing sent more than {args.after} days ago is still unanswered.")
        print("(follow-ups only cover email you marked sent: `jobfleet mark <job-id> sent`)")
        return 0
    for row in pending[: args.limit]:
        out = outreach.followup(p, row)
        print(f"  drafted   {out['to']}  Re: {row['subject'][:50]}")
    print(f"\nOne follow-up per thread, then it stops. Send them yourself.")
    return 0


def cmd_run(args) -> int:
    started = time.time()
    for name, step in (("find", cmd_find), ("apply", cmd_apply), ("reach", cmd_reach)):
        if config.stopped():
            print("kill switch is set -- stopping")
            return 1
        print(f"\n== {name} ==")
        try:
            step(args)
        except llm.BudgetExceeded as exc:
            print(f"\nstopped on the spend ceiling: {exc}")
            break
    report = llm.spend_report()
    print(f"\ndone in {int(time.time() - started)}s  ·  about ${report['estimated_usd']:.2f}  ·  "
          f"{int(report['cache_hit_rate'] * 100)}% of calls served from cache")
    return 0


def cmd_watch(args) -> int:
    seconds = _duration(args.every)
    print(f"loop every {args.every}. ctrl-c or `jobfleet stop` to halt.")
    while True:
        if config.stopped():
            print("halted by kill switch; checking again in 60s")
            time.sleep(60)
            continue
        try:
            cmd_run(args)
        except config.Halted:
            print("halted mid-run")
        except Exception as exc:
            print(f"cycle failed: {exc}")
        cache.sweep()
        time.sleep(seconds)


def _duration(text: str) -> int:
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return int(float(text[:-1]) * units[text[-1]]) if text[-1] in units else int(text)


def cmd_dash(args) -> int:
    dash_profile = args.profile or ""
    from . import dashboard

    dashboard.serve(dash_profile, port=args.port)
    return 0


def cmd_board(args) -> int:
    p = _p(args)
    if args.action == "push":
        print(f"pushed {board.push(p)} jobs")
    elif args.action == "pull":
        print(f"pulled {board.pull(p)} jobs")
    print(json.dumps(board.summary(), indent=1))
    return 0


def cmd_mark(args) -> int:
    ok = analytics.mark(args.kind, args.job_id, args.outcome)
    print("recorded" if ok else "no matching application or draft for that job id")
    return 0 if ok else 1


def cmd_schedule(args) -> int:
    from . import schedule

    if args.remove:
        print(schedule.remove())
        return 0
    print(schedule.install(hours=args.every, profile=args.profile or ""))
    print("`jobfleet stop` pauses it without touching the schedule.")
    print("`jobfleet schedule --remove` takes it back out.")
    return 0


def cmd_export(args) -> int:
    print(f"wrote {analytics.export_csv(args.to)}")
    return 0


def cmd_stats(args) -> int:
    report = analytics.report()
    spend = llm.spend_report()

    print("\n  applications")
    for key, n in sorted(report["applications"].items()) or [("none yet", 0)]:
        print(f"    {key:<28}{n}")
    print("\n  drafts")
    for key, n in sorted(report["drafts"].items()) or [("none yet", 0)]:
        print(f"    {key:<28}{n}")

    for kind in ("resume", "email"):
        print(f"\n  {kind} angles          trials   score   outcomes")
        for name, s in analytics.rank(kind):
            print(f"    {name:<20}{s['trials']:>6}{s['rate']:>8}   {s['by_outcome'] or ''}")
        if all(s["trials"] < analytics.MIN_TRIALS for _, s in analytics.rank(kind)):
            print(f"    (still exploring -- needs {analytics.MIN_TRIALS} results per angle to call one)")

    print(f"\n  cost this session   ${spend['estimated_usd']:.2f} of ${spend['budget_usd']:.2f} ceiling")
    print(f"  cache               {cache.stats()['entries']} entries, "
          f"{int(spend['cache_hit_rate'] * 100)}% hit rate this session")
    if args.json:
        print("\n" + json.dumps({"analytics": report, "cache": cache.stats(), "spend": spend}, indent=1))
    return 0


def cmd_agent(args) -> int:
    """Verbs for Claude Code to drive. JSON in, JSON out, no API key involved."""
    from . import agent

    p = _p(args)
    try:
        if args.verb == "status":
            return agent.status(p)
        if args.verb == "add-jobs":
            return agent.add_jobs(p, agent.stdin_json())
        if args.verb == "queue":
            return agent.queue(p, args.limit, args.min_score)
        if args.verb == "posting":
            return agent.posting(p, args.job)
        if args.verb == "save-resume":
            return agent.save_resume(p, args.job, args.file, args.variant)
        if args.verb == "fields":
            return agent.fields(p, args.job)
        if args.verb == "fill":
            payload = agent.stdin_json()
            return agent.fill(p, args.job, payload.get("fields", payload), args.file)
        if args.verb == "submit":
            return agent.submit(p, args.job)
        if args.verb == "contact":
            return agent.contact(p, args.job, agent.stdin_json())
        if args.verb == "draft":
            return agent.draft(p, args.job, agent.stdin_json())
        if args.verb == "send":
            return agent.send(p, args.draft)
        print(f"unknown verb: {args.verb}")
        return 1
    finally:
        if args.verb in ("submit", "close"):
            agent.close()


def cmd_send(args) -> int:
    p = _p(args)
    from . import outreach

    rows = db.rows(
        "SELECT * FROM drafts WHERE profile=? AND status='drafted' ORDER BY at LIMIT ?",
        (p.name, args.limit))
    if not rows:
        print("no drafts waiting")
        return 0
    if not p.raw.get("auto_send", False):
        print(f"{len(rows)} drafts waiting, but auto_send is off in your profile.")
        print("They are in your Gmail drafts. Set `auto_send: true` to send from here.")
        return 1
    for row in rows:
        result = outreach.send_draft(p, row)
        print(f"  {result['status']:<9} {row['subject'][:60]}"
              f"{'  ' + result.get('reason', '') if result['status'] != 'sent' else ''}")
    return 0


def cmd_stop(args) -> int:
    config.stop()
    print(f"stopped. {config.STOP_FILE} exists; every loop halts. `jobfleet resume` to clear.")
    return 0


def cmd_resume(args) -> int:
    config.resume()
    print("resumed")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="jobfleet", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", help="profile name (defaults to $JOBFLEET_PROFILE)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, **kw):
        s = sub.add_parser(name, **kw)
        s.set_defaults(fn=fn)
        return s

    def cycle_args(s):
        s.add_argument("--limit", type=int, default=20)
        s.add_argument("--min-score", type=float, default=0.55, dest="min_score")
        s.add_argument("--dry", action="store_true", help="fill everything but never submit")
        return s

    add("setup", cmd_setup, help="build your profile from your resume")
    add("enrich", cmd_enrich, help="read your GitHub/portfolio into your profile")
    add("doctor", cmd_doctor, help="check the install")
    add("login", cmd_login, help="sign into the sites that need it, once")

    f = add("find", cmd_find, help="search for jobs and score them")
    f.add_argument("--limit", type=int, default=40)
    cycle_args(add("apply", cmd_apply, help="fill and submit applications"))
    r = add("reach", cmd_reach, help="find people and draft emails")
    r.add_argument("--limit", type=int, default=10)
    fu = add("followup", cmd_followup, help="second touch on unanswered email")
    fu.add_argument("--after", type=int, default=5, help="days of silence first")
    fu.add_argument("--limit", type=int, default=10)
    cycle_args(add("run", cmd_run, help="find, apply, reach"))
    w = cycle_args(add("watch", cmd_watch, help="keep running in this terminal"))
    w.add_argument("--every", default="6h")
    s = add("schedule", cmd_schedule, help="keep running without this terminal")
    s.add_argument("--every", type=int, default=6, help="hours between runs")
    s.add_argument("--remove", action="store_true")

    d = add("dash", cmd_dash, help="the control panel")
    d.add_argument("--port", type=int, default=8787)
    b = add("board", cmd_board, help="sync the shared job board")
    b.add_argument("action", choices=["push", "pull", "status"])
    m = add("mark", cmd_mark, help="record what happened with a job")
    m.add_argument("job_id")
    m.add_argument("outcome", choices=list(analytics.OUTCOMES))
    m.add_argument("--kind", default="email", choices=["email", "resume"])
    st = add("stats", cmd_stats, help="what is working")
    st.add_argument("--json", action="store_true")
    e = add("export", cmd_export, help="everything as a CSV")
    e.add_argument("--to", default="")
    sd = add("send", cmd_send, help="send drafts (needs auto_send in your profile)")
    sd.add_argument("--limit", type=int, default=10)

    ag = add("agent", cmd_agent, help="JSON verbs for Claude Code to drive (no API key)")
    ag.add_argument("verb", choices=["status", "add-jobs", "queue", "posting", "save-resume",
                                     "fields", "fill", "submit", "contact", "draft",
                                     "send", "close"])
    ag.add_argument("--job", default="", help="job id")
    ag.add_argument("--file", default="", help="path to a resume file")
    ag.add_argument("--variant", default="agent")
    ag.add_argument("--draft", type=int, default=0)
    ag.add_argument("--limit", type=int, default=20)
    ag.add_argument("--min-score", type=float, default=0.0, dest="min_score")

    add("stop", cmd_stop, help="halt everything")
    add("resume", cmd_resume, help="undo stop")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except config.Halted as exc:
        print(f"halted: {exc}")
        return 1
    except llm.BudgetExceeded as exc:
        print(f"\nspend ceiling reached: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\nstopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
