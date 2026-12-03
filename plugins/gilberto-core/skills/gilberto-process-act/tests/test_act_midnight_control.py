import pytest
from act_helpers import DAY, intention, put

OLD = "journey/2026/03/2026-03-04.md"


def run(act, now, **kw):
    return act("run", f"--intention={intention(**kw)}", "--confirmed=yes", env={"GILBERTO_NOW": now})


def n_calls(fake_log):
    return len(fake_log.read_text().splitlines()) if fake_log.exists() else 0


def test_distinct_id_next_day_executes(act, fake_log):
    run(act, "2026-03-05T23:59:00", id="a")
    code, out, _ = run(act, "2026-03-06T00:01:00", id="b")
    assert code == 0 and out["status"] == "ok" and n_calls(fake_log) == 2


# C2 — exact id match across days: a prefix id is a different id
@pytest.mark.parametrize("first,second", [("i-10", "i-1"), ("i-1", "i-10"), ("a", "ab")])
def test_prefix_ids_distinct_across_days(act, fake_log, first, second):
    assert run(act, "2026-03-05T10:00:00", id=first)[1]["status"] == "ok"
    code, out, _ = run(act, "2026-03-06T10:00:00", id=second)
    assert code == 0 and out["status"] == "ok" and n_calls(fake_log) == 2


# C3 — an id mentioned outside the managed actions block is not a trace
def test_id_in_prose_outside_actions_block_not_a_trace(act, avault, fake_log):
    put(avault, DAY, "---\n---\n\n# day\n\nnote <!-- id:i-1 -->\n\n## Actions\n\n<!-- gilberto:actions -->\n- 10:00 x — executed — u <!-- id:z -->\n<!-- /gilberto:actions -->\n")
    code, out, _ = run(act, "2026-03-06T10:00:00")
    assert code == 0 and out["status"] == "ok" and n_calls(fake_log) == 1


# C4 — an unreadable unrelated earlier note never blocks a new id: executes, traced, old bytes untouched
@pytest.mark.parametrize("bad", [b"---\n---\n\xff\xfe\n## Links\n", b"---\n---\n\n<!-- gilberto:actions -->\n"], ids=["non-utf8", "unpaired"])
def test_corrupt_earlier_note_does_not_block(act, avault, fake_log, bad):
    put(avault, OLD, bad)
    code, out, _ = run(act, "2026-03-05T10:15:00")
    assert code == 0 and out["status"] == "ok" and n_calls(fake_log) == 1
    assert "id:i-1" in (avault / DAY).read_text() and (avault / OLD).read_bytes() == bad
