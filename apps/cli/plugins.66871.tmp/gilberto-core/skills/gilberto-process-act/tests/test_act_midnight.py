import json

import pytest
from act_helpers import intention


def calls(fake_log):
    return [json.loads(x) for x in fake_log.read_text().splitlines()] if fake_log.exists() else []


def run(act, now, confirmed="yes", **kw):
    return act("run", f"--intention={intention(**kw)}", f"--confirmed={confirmed}", env={"GILBERTO_NOW": now})


# AC-6 / r0-1 — W1: lookup spans any earlier day, not only the previous one
@pytest.mark.parametrize(
    "first,second",
    [
        ("2026-03-05T23:59:00", "2026-03-06T00:01:00"),
        ("2026-02-28T23:59:00", "2026-03-01T00:01:00"),
        ("2026-12-31T23:59:00", "2027-01-01T00:01:00"),
        ("2026-03-05T10:00:00", "2026-03-07T10:00:00"),
        ("2026-03-05T10:00:00", "2026-04-14T10:00:00"),
    ],
)
def test_same_id_next_day_skipped(act, fake_log, first, second):
    assert run(act, first)[1]["status"] == "ok"
    code, out, _ = run(act, second)
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1


def test_same_id_after_intermediate_day_without_id_skipped(act, fake_log):
    run(act, "2026-03-05T10:00:00")
    assert run(act, "2026-03-06T10:00:00", id="x")[1]["status"] == "ok"
    code, out, _ = run(act, "2026-03-07T10:00:00")
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 2


# W3 — any traced status counts, not only executed
def test_prior_day_declined_trace_skips(act, fake_log):
    assert run(act, "2026-03-05T10:00:00", confirmed="no")[1]["status"] == "declined"
    code, out, _ = run(act, "2026-03-06T10:00:00")
    assert code == 0 and out["status"] == "skipped" and calls(fake_log) == []


def test_prior_day_failed_trace_skips(act, fake_log):
    code, out, _ = run(act, "2026-03-05T10:00:00", params={"errors": True})
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_FAILED"
    code, out, _ = run(act, "2026-03-06T10:00:00", params={"errors": True})
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1


def test_same_id_next_day_writes_no_second_trace(act, avault, fake_log):
    run(act, "2026-03-05T23:59:00")
    run(act, "2026-03-06T00:01:00")
    day2 = avault / "journey/2026/03/2026-03-06.md"
    assert not day2.exists() or "id:i-1" not in day2.read_text()


# W6 — second-run --confirmed value must not bypass the cross-day idempotency lookup
def test_same_id_next_day_confirmed_no_skipped(act, avault, fake_log):
    assert run(act, "2026-03-05T10:00:00")[1]["status"] == "ok"
    code, out, _ = run(act, "2026-03-06T10:00:00", confirmed="no")
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1
    day2 = avault / "journey/2026/03/2026-03-06.md"
    assert not day2.exists() or "id:i-1" not in day2.read_text()
