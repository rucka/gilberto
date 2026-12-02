import datetime

import pytest
from surface_helpers import note_rel, playbook

SUM = "gilberto-capability-intelligence-summarize"


@pytest.fixture
def full(svault):
    for ev in ("pre-meeting", "weekly", "on-demand"):
        playbook(svault, event=ev)
    return svault


ARGS = {
    "weekly": ("--archetype=weekly",),
    "pre-meeting": ("--archetype=pre-meeting", "--meeting=Acme sync"),
    "on-demand": ("--archetype=on-demand", "--query=pricing"),
}


@pytest.mark.parametrize("a", ARGS)
def test_ac1_plan_json_per_archetype(surface, full, a):
    code, out, _ = surface("plan", "--date=2026-07-10", *ARGS[a])
    assert code == 0
    assert out["status"] == "ok" and out["archetype"] == a and out["date"] == "2026-07-10"
    assert out["note"] is None and out["routes"] == []
    assert out["steps"] == [{"skill": SUM, "contributor": "core"}]
    assert out["query"] == {"weekly": None, "pre-meeting": "Acme sync", "on-demand": "pricing"}[a]
    assert list(out) == ["status", "archetype", "date", "window", "query", "note", "steps", "routes"]


def test_ac1_default_archetype_is_morning(surface):
    assert surface("plan", "--date=2026-07-10")[1]["archetype"] == "morning-briefing"
    assert surface("plan", "--date=2026-07-10", "--archetype=morning-briefing")[1]["note"] == note_rel()


@pytest.mark.parametrize(
    "a,since",
    [("morning-briefing", "2026-07-09"), ("weekly", "2026-07-04"), ("pre-meeting", "2026-06-11"), ("on-demand", "2026-06-11")],
)
def test_ac2_windows(surface, full, a, since):
    extra = ARGS.get(a, ())
    out = surface("plan", "--date=2026-07-10", f"--archetype={a}", *[x for x in extra if not x.startswith("--archetype")])[1]
    assert out["window"] == {"since": since, "until": "2026-07-10"}


def test_ac2_default_date_today(surface, full):
    d = datetime.date.today()
    w = surface("plan", *ARGS["weekly"])[1]["window"]
    assert w == {"since": (d - datetime.timedelta(days=6)).isoformat(), "until": d.isoformat()}


@pytest.mark.parametrize(
    "argv",
    [
        ("--archetype=pre-meeting",),
        ("--archetype=pre-meeting", "--meeting="),
        ("--archetype=pre-meeting", "--meeting=  "),
        ("--archetype=on-demand",),
        ("--archetype=on-demand", "--query="),
        ("--archetype=on-demand", "--meeting=x", "--query=y"),
        ("--archetype=pre-meeting", "--meeting=x", "--query=y"),
        ("--archetype=weekly", "--query=y"),
        ("--archetype=weekly", "--meeting=y"),
        ("--query=y",),
        ("--meeting=y",),
        ("--archetype=nope",),
        ("--archetype=",),
    ],
)
def test_ac3_invalid_args(surface, full, argv):
    code, out, _ = surface("plan", *argv)
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_ac3_query_trimmed(surface, full):
    assert surface("plan", "--archetype=on-demand", "--query=  pricing  ")[1]["query"] == "pricing"


@pytest.mark.parametrize("a", ARGS)
def test_ac4_no_idempotent_skip_and_force_irrelevant(surface, full, a):
    for extra in ((), ("--force",)):
        out = surface("plan", "--date=2026-07-10", *ARGS[a], *extra)[1]
        assert out["status"] == "ok" and out["note"] is None and len(out["steps"]) == 1


@pytest.mark.parametrize("a", ARGS)
def test_plan_read_only_and_no_note_needed(surface, full, tree, a):
    (full / note_rel()).unlink()
    before = tree(full)
    assert surface("plan", "--date=2026-07-10", *ARGS[a])[0] == 0
    assert tree(full) == before


@pytest.mark.parametrize("a", ARGS)
def test_playbook_missing(surface, svault, a):
    code, out, _ = surface("plan", *ARGS[a])
    assert code == 1 and out["errors"][0]["code"] == "PLAYBOOK_NOT_FOUND"
    assert out["errors"][0]["event"] == a


@pytest.mark.parametrize("a", ARGS)
def test_non_summarize_entry_invalid_playbook(surface, full, a):
    playbook(full, "bad", ("gilberto-capability-fetch",), event=a)
    code, out, _ = surface("plan", *ARGS[a])
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PLAYBOOK"


def test_contributor_merges_per_archetype(surface, full):
    playbook(full, "acme", ("acme-x-summarize",), event="weekly")
    steps = surface("plan", *ARGS["weekly"])[1]["steps"]
    assert steps == [{"skill": SUM, "contributor": "core"}, {"skill": "acme-x-summarize", "contributor": "acme"}]
    assert len(surface("plan", *ARGS["on-demand"])[1]["steps"]) == 1


def test_morning_playbook_not_used_by_other_archetype(surface, svault):
    assert surface("plan", *ARGS["weekly"])[0] == 1


def test_write_unchanged_rejects_archetype(surface, full):
    code, out, _ = surface("write", "--date=2026-07-10", "--body=x", "--archetype=weekly")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
