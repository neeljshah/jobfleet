"""Checks for the logic that would silently break things.

No network, no browser, no API key. Run with:  python -m pytest tests/ -q
"""
from __future__ import annotations

import os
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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
    print("all checks passed")
