import datetime

from surface_helpers import END, NOTE, START, note_rel, playbook, put


def test_ac1_plan_json(surface):
    code, out, _ = surface("plan", "--date=2026-07-10")
    assert code == 0
    assert out == {
        "status": "ok",
        "archetype": "morning-briefing",
        "date": "2026-07-10",
        "window": {"since": "2026-07-09", "until": "2026-07-10"},
        "query": None,
        "note": "journey/2026/07/2026-07-10.md",
        "steps": [{"skill": "gilberto-capability-intelligence-summarize", "contributor": "core"}],
        "routes": [],
    }


def test_default_date_is_local_today(surface):
    code, out, _ = surface("plan")
    d = datetime.date.today()
    assert code == 0 and out["date"] == d.isoformat() and out["window"]["since"] == (d - datetime.timedelta(days=1)).isoformat()


def test_window_crosses_month(surface):
    assert surface("plan", "--date=2026-03-01")[1]["window"] == {"since": "2026-02-28", "until": "2026-03-01"}


def test_ac8_contributor_merges_after_core(surface, svault):
    playbook(svault, "acme", ("acme-x-summarize", "gilberto-capability-intelligence-summarize"))
    steps = surface("plan", "--date=2026-07-10")[1]["steps"]
    assert steps == [
        {"skill": "gilberto-capability-intelligence-summarize", "contributor": "core"},
        {"skill": "acme-x-summarize", "contributor": "acme"},
    ]


def test_note_missing_is_ok(surface, svault):
    code, out, _ = surface("plan", "--date=2026-07-11", root=svault)
    assert code == 0 and out["status"] == "ok" and out["note"] == note_rel("2026-07-11")


def test_ac4_nonempty_block_skips_and_force_overrides(surface, svault):
    put(svault, note_rel(), NOTE + f"\n## Briefing\n\n{START}\nhello\n{END}\n")
    code, out, _ = surface("plan", "--date=2026-07-10")
    assert code == 0 and out["status"] == "skipped (idempotent)" and out["steps"] == []
    code, out, _ = surface("plan", "--date=2026-07-10", "--force")
    assert out["status"] == "ok" and len(out["steps"]) == 1


def test_empty_block_does_not_skip(surface, svault):
    put(svault, note_rel(), NOTE + f"\n## Briefing\n\n{START}\n\n{END}\n")
    assert surface("plan", "--date=2026-07-10")[1]["status"] == "ok"


def test_plan_is_read_only(surface, svault, tree):
    before = tree(svault)
    surface("plan", "--date=2026-07-10")
    assert tree(svault) == before


def test_no_playbook(surface, svault):
    (svault / "anatomy/playbooks/surface/morning-briefing/core.md").unlink()
    code, out, _ = surface("plan")
    assert code == 1 and out["errors"][0]["code"] == "PLAYBOOK_NOT_FOUND"


def test_non_summarize_entry_invalid_playbook(surface, svault):
    playbook(svault, "bad", ("gilberto-capability-fetch",))
    code, out, _ = surface("plan")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PLAYBOOK"


def test_invalid_args(surface):
    for argv in (("plan", "--date=2026-13-01"), ("plan", "--date=nope"), ("plan", "--bogus"), ()):
        code, out, _ = surface(*argv)
        assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS", argv


def test_unpaired_markers(surface, svault):
    put(svault, note_rel(), NOTE + f"\n## Briefing\n\n{START}\nx\n")
    code, out, _ = surface("plan", "--date=2026-07-10")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_BRIEFING"


def test_duplicate_markers(surface, svault):
    put(svault, note_rel(), NOTE + f"\n{START}\na\n{END}\n{START}\nb\n{END}\n")
    assert surface("plan", "--date=2026-07-10")[1]["errors"][0]["code"] == "INVALID_BRIEFING"


def test_non_utf8_note(surface, svault):
    (svault / note_rel()).write_bytes(b"\xff\xfe\x00bad")
    code, out, _ = surface("plan", "--date=2026-07-10")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING"
