"""jobfleet command line.

    jobfleet doctor                 check the install
    jobfleet login                  sign into the sites that need it, once
    jobfleet find                   search for jobs and score them
    jobfleet apply [--dry]          fill and submit applications
    jobfleet reach                  find people and draft emails to them
    jobfleet run                    find, apply, reach -- the whole loop
    jobfleet watch [--every 6h]     run the loop on a schedule
    jobfleet dash                   open the local control panel
    jobfleet board push|pull        sync the shared job board
    jobfleet mark <job-id> <outcome>  record a reply/interview/offer
    jobfleet stats                  what is working
    jobfleet stop | resume          the kill switch
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import analytics, apply, board, cache, config, db, discover, llm, outreach, people


def _p(args) -> config.Profile:
    return config.load(args.profile)


def cmd_doctor(args) -> int:
    p = None
    try:
        p = _p(args)
    except SystemExit:
        pass  # reported as a MISSING row below
    checks = [
        ("anthropic key", llm.have_credentials(), "set ANTHROPIC_API_KEY or run `ant auth login`"),
        ("profile", p is not None, "copy profiles/example.yaml to profiles/<you>.yaml"),
        ("resume", bool(p and p.resume_text), "set resume_path in your profile"),
        ("playwright", _has("playwright"), "pip install playwright && playwright install chrome"),
        ("gmail drafts", outreach.gmail_ready(), "optional: put credentials.json in ~/.jobfleet"),
        ("shared board", board.summary().get("enabled", False), "optional: set JOBFLEET_BOARD"),
    ]
    for name, ok, hint in checks:
        print(f"  {name:<15}{'ok' if ok else 'MISSING':<8}{'' if ok else hint}")
    print(f"\n  kill switch    {'SET (nothing will run)' if config.stopped() else 'clear'}")
    print(f"  data           {config.home()}")
    return 0


def _has(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def cmd_login(args) -> int:
    apply.login(_p(args))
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
        print("no applied-to jobs without outreach yet")
        return 0
    for job in rows:
        for contact in people.prospect(p, job):
            out = outreach.draft(p, contact, job)
            print(f"  {out['status']:<9} {contact['name']} <{contact['email']}> "
                  f"({contact['email_confidence']:.2f})  {out.get('subject','')[:50]}")
    print(f"\ndrafts are in {outreach.drafts_folder(p)} or your Gmail drafts. You send them.")
    return 0


def cmd_run(args) -> int:
    for step in (cmd_find, cmd_apply, cmd_reach):
        if config.stopped():
            print("kill switch is set -- stopping")
            return 1
        step(args)
    print(json.dumps(llm.spend_report(), indent=1))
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


def cmd_stats(args) -> int:
    print(json.dumps(analytics.report(), indent=1))
    print(json.dumps({"cache": cache.stats(), "spend": llm.spend_report()}, indent=1))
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

    add("doctor", cmd_doctor)
    add("login", cmd_login)
    f = add("find", cmd_find); f.add_argument("--limit", type=int, default=40)
    a = add("apply", cmd_apply)
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--min-score", type=float, default=0.55, dest="min_score")
    a.add_argument("--dry", action="store_true", help="fill everything but never submit")
    r = add("reach", cmd_reach); r.add_argument("--limit", type=int, default=10)
    run = add("run", cmd_run)
    run.add_argument("--limit", type=int, default=20)
    run.add_argument("--min-score", type=float, default=0.55, dest="min_score")
    run.add_argument("--dry", action="store_true")
    w = add("watch", cmd_watch)
    w.add_argument("--every", default="6h")
    w.add_argument("--limit", type=int, default=20)
    w.add_argument("--min-score", type=float, default=0.55, dest="min_score")
    w.add_argument("--dry", action="store_true")
    d = add("dash", cmd_dash); d.add_argument("--port", type=int, default=8787)
    b = add("board", cmd_board); b.add_argument("action", choices=["push", "pull", "status"])
    m = add("mark", cmd_mark)
    m.add_argument("job_id")
    m.add_argument("outcome", choices=["reply", "interview", "offer", "rejection"])
    m.add_argument("--kind", default="email", choices=["email", "resume"])
    add("stats", cmd_stats)
    add("stop", cmd_stop)
    add("resume", cmd_resume)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except config.Halted as exc:
        print(f"halted: {exc}")
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
