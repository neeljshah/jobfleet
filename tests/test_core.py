"""Checks for the logic that would silently break things.

No network, no browser, no API key. Run with:  python -m pytest tests/ -q
"""
from __future__ import annotations

import json
import os
import pathlib
import tempfile

os.environ["JOBFLEET_HOME"] = tempfile.mkdtemp(prefix="jobfleet-test-")

from jobfleet import analytics, answers, cache, config, db, llm  # noqa: E402


def test_fingerprint_is_stable_across_people():
    # The whole shared board depends on this: two friends who find the same req
    # must produce the same id, including when one has tracking params on the URL.
    a = db.fingerprint("Acme Corp", "Backend Engineer", "https://acme.com/jobs/42?src=li")
    b = db.fingerprint("  acme corp ", "backend engineer", "https://acme.com/jobs/42/")
    assert a == b
    assert a != db.fingerprint("Acme Corp", "Frontend Engineer", "https://acme.com/jobs/43")


def test_cache_roundtrip_and_expiry():
    k = cache.key("t", {"x": 1})
    assert cache.get(k) is None
    cache.put(k, {"hello": "world"}, ttl=60)
    assert cache.get(k) == {"hello": "world"}
    cache.put(k, "stale", ttl=-1)
    assert cache.get(k) is None  # expired entries must not be served


def test_cache_key_is_order_independent():
    assert cache.key("t", {"a": 1, "b": 2}) == cache.key("t", {"b": 2, "a": 1})


def test_kill_switch():
    config.resume()
    assert not config.stopped()
    config.check_stop()  # must not raise
    config.stop()
    assert config.stopped()
    try:
        config.check_stop()
        raise AssertionError("check_stop must raise while the kill switch is set")
    except config.Halted:
        pass
    config.resume()


def test_request_shape_respects_model_capabilities():
    # Haiku rejects adaptive thinking and effort; sending them is a 400.
    haiku = llm._build("hi", "sys", "claude-haiku-4-5", "high", 100, None, None)
    assert "thinking" not in haiku
    assert "effort" not in haiku.get("output_config", {})

    opus = llm._build("hi", "sys", "claude-opus-5", "high", 100, None, None)
    assert opus["thinking"] == {"type": "adaptive"}
    assert opus["output_config"]["effort"] == "high"
    # Sampling params were removed on these models -- we must never send them.
    assert not {"temperature", "top_p", "top_k"} & set(opus)


def test_cache_breakpoint_only_when_prefix_can_clear_the_minimum():
    short = llm._build("hi", "tiny system", "claude-opus-5", "medium", 100, None, None)
    assert "cache_control" not in short["system"][0]
    long = llm._build("hi", "x" * 5000, "claude-opus-5", "medium", 100, None, None)
    assert long["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_canned_answers_never_guess():
    p = config.Profile(
        name="Sam Reed", email="sam@example.com", phone="555-0100",
        answers={"authorized to work": "Yes"},
    )
    assert answers.canned(p, "First Name") == "Sam"
    assert answers.canned(p, "Last name *") == "Reed"
    assert answers.canned(p, "Email Address") == "sam@example.com"
    assert answers.canned(p, "Are you authorized to work in the US?") == "Yes"
    # Nothing in the profile covers this -- must return empty, not invent.
    assert answers.canned(p, "Describe a conflict you resolved") == ""


def test_model_routing_defaults_and_overrides():
    p = config.Profile()
    assert p.model_for("sort") == "claude-haiku-4-5"   # bulk scoring stays cheap
    assert p.model_for("judge") == "claude-opus-5"
    assert config.Profile(models={"sort": "claude-sonnet-5"}).model_for("sort") == "claude-sonnet-5"


def test_variant_selection_covers_every_option():
    seen = {analytics.pick_variant("email", "tester") for _ in range(300)}
    assert seen <= set(analytics.VARIANTS["email"])
    assert len(seen) > 1  # epsilon-greedy must keep exploring


def test_usage_pricing_counts_cache_reads_cheaply():
    plain = llm.Usage(model="claude-opus-5", input_tokens=1_000_000)
    cached = llm.Usage(model="claude-opus-5", cache_read=1_000_000)
    assert round(plain.dollars, 2) == 5.00
    assert cached.dollars < plain.dollars / 5  # cache reads are ~0.1x


def test_application_record_is_idempotent_per_person():
    db.save_job({"company": "Acme", "title": "SRE", "url": "https://a.co/1"}, "tester")
    jid = db.fingerprint("Acme", "SRE", "https://a.co/1")
    db.record_application(jid, "tester", "filled")
    db.record_application(jid, "tester", "submitted", detail="done")
    rows = db.rows("SELECT status, detail FROM applications WHERE job_id=? AND profile=?", (jid, "tester"))
    assert len(rows) == 1 and rows[0]["status"] == "submitted"


def test_parallel_preserves_order_and_survives_failures():
    from jobfleet import pool

    def flaky(n):
        if n == 3:
            raise ValueError("boom")
        return n * 10

    out = pool.par_map(flaky, [1, 2, 3, 4, 5], workers=4, label="test")
    assert out == [10, 20, None, 40, 50]      # order preserved, failure isolated
    assert pool.kept(out) == [10, 20, 40, 50]


def test_parallel_stops_when_the_kill_switch_is_set():
    from jobfleet import pool

    config.stop()
    try:
        assert pool.par_map(lambda n: n, [1, 2, 3], workers=3) == [None, None, None]
    finally:
        config.resume()


def test_budget_ceiling_blocks_before_spending_more():
    from jobfleet import llm as L

    before_budget, before_spend = L._budget, list(L._spend)
    try:
        L.set_budget(1.0)
        L._charge(L.Usage(model="claude-opus-5", output_tokens=1_000_000))  # ~$25
        try:
            L.check_budget()
            raise AssertionError("check_budget must raise once the ceiling is passed")
        except L.BudgetExceeded:
            pass
    finally:
        L._budget, L._spend[:] = before_budget, before_spend


def test_ats_finds_the_terms_a_posting_leans_on():
    from jobfleet import ats

    posting = ("We need a backend engineer with strong Kubernetes and Postgres experience. "
               "You will own Kubernetes deployments and tune Postgres. Kubernetes matters here. "
               "Postgres tuning is a daily task. Terraform experience is a plus, real Terraform.")
    strong = "Backend engineer. Ran Kubernetes clusters, tuned Postgres, wrote Terraform modules."
    weak = "Frontend developer. Built React components and CSS animations."

    good, bad = ats.coverage(strong, posting), ats.coverage(weak, posting)
    assert good["score"] > bad["score"]
    assert "kubernetes" in " ".join(good["matched"])
    assert "kubernetes" in " ".join(bad["missing"])
    assert ats.improve_hint(bad)          # weak draft gets an actionable retry hint
    assert not ats.improve_hint(good) or good["score"] < 1.0


def test_ats_is_quiet_on_a_posting_too_short_to_judge():
    from jobfleet import ats

    report = ats.coverage("anything", "Apply now.")
    assert report["score"] == 1.0 and report["missing"] == []


def test_export_writes_a_csv_with_a_header():
    import csv
    import tempfile

    from jobfleet import analytics as A

    db.save_job({"company": "Globex", "title": "SRE", "url": "https://g.co/1"}, "tester")
    target = str(pathlib.Path(tempfile.mkdtemp()) / "out.csv")
    A.export_csv(target)
    with open(target, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and "company" in rows[0]


def test_log_accepts_payloads_that_reuse_its_own_parameter_names():
    # Real callers do `db.log("apply", profile, jid, **result)` where result
    # carries its own job_id/kind/status. Without positional-only parameters
    # that raises TypeError at runtime, in the paths only a live run reaches.
    db.log("apply", "tester", "job123", job_id="job123", kind="resume", status="submitted")
    # A variant name outside VARIANTS, so this probe cannot skew the real tallies.
    db.log("outcome", "tester", "job123", kind="email", variant="probe-only", outcome="reply")
    rows = db.rows("SELECT payload FROM events WHERE kind='outcome' ORDER BY id DESC LIMIT 1")
    assert json.loads(rows[0]["payload"])["variant"] == "probe-only"


def test_record_application_accepts_the_shape_apply_actually_sends():
    # apply._finish does `record_application(jid, name, result["status"], **result)`
    # and result carries job_id, status, variant, screenshot, detail...
    jid = db.save_job({"company": "Umbrella", "title": "Ops", "url": "https://u.co/1"}, "tester")
    result = {"job_id": jid, "status": "submitted", "variant": "impact",
              "resume_path": "/tmp/r.pdf", "screenshot": "/tmp/s.png",
              "detail": "submitted", "filled": 12, "unanswered": []}
    db.record_application(jid, "tester", result["status"], **result)
    row = db.rows("SELECT status, variant FROM applications WHERE job_id=?", (jid,))[0]
    assert row["status"] == "submitted" and row["variant"] == "impact"


def test_mark_feeds_the_variant_table():
    jid = db.save_job({"company": "Initech", "title": "Dev", "url": "https://i.co/1"}, "tester")
    db.save_draft({"job_id": jid, "profile": "tester", "subject": "hi", "variant": "brief"})
    assert analytics.mark("email", jid, "sent")
    assert analytics.mark("email", jid, "reply")
    tally = dict(analytics.rank("email"))["brief"]
    assert tally["trials"] >= 2 and tally["by_outcome"].get("reply") == 1
    assert not analytics.mark("email", "no-such-job", "reply")


def test_every_cli_command_parses():
    from jobfleet.cli import build_parser

    parser = build_parser()
    for argv in (
        ["setup"], ["doctor"], ["login"], ["find", "--limit", "5"], ["apply", "--dry"],
        ["reach"], ["followup", "--after", "3"], ["run"], ["watch", "--every", "6h"],
        ["schedule", "--every", "6"], ["schedule", "--remove"], ["dash", "--port", "9000"],
        ["board", "pull"], ["mark", "abc", "sent"], ["mark", "abc", "reply", "--kind", "resume"],
        ["stats", "--json"], ["export"], ["stop"], ["resume"],
    ):
        assert parser.parse_args(argv).fn is not None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
    print("all checks passed")
