import pytest
from next_helpers import NOW, note

MARK = '<!-- gilberto:evolve-item {"seed":"intelligence","slug":"%s"} -->'
OPEN = "  - [ ] accept\n  - [ ] reject"


def block(*items):
    return "## Summary\n\n<!-- gilberto:evolve -->\n### Evolution proposals\n\n" + "\n".join(items) + "\n<!-- /gilberto:evolve -->\n"


def item(kind, key, subs=OPEN):
    return f"- {kind} `{key}` — 3 {MARK % key}\n{subs}"


def review(out):
    return [o for o in out["options"] if o["source"] == "review"]


@pytest.mark.parametrize("subs", ["  - accepted 2026-03-05", "  - rejected 2026-03-05"])
def test_decided_item_not_ranked(nxt, nvault, subs):
    note(nvault, "2026-03-05", block(item("topic", "ai", subs)))
    assert nxt(f"--date={NOW}")[1]["options"] == []


def test_only_pending_survives_beside_decided(nxt, nvault):
    note(nvault, "2026-03-05", block(item("topic", "ai", "  - accepted 2026-03-05"), item("topic", "cooking")))
    out = review(nxt(f"--date={NOW}")[1])
    assert len(out) == 1 and "cooking" in out[0]["text"]


def test_same_pending_item_in_three_notes_is_one_option_newest(nxt, nvault):
    for d in ("2026-03-03", "2026-03-04", "2026-03-05"):
        note(nvault, d, block(item("topic", "ai")))
    out = review(nxt(f"--date={NOW}")[1])
    assert len(out) == 1 and "2026-03-05" in out[0]["id"]


def test_duplicates_do_not_crowd_limit(nxt, nvault):
    for d in ("2026-03-03", "2026-03-04", "2026-03-05"):
        note(nvault, d, block(item("topic", "ai")))
    (nvault / "journey" / "tasks.md").write_text("- [ ] call dentist\n")
    out = nxt(f"--date={NOW}", "--limit=2")[1]
    assert sorted(o["source"] for o in out["options"]) == ["review", "task"]


def _old_new(nvault, old, new):
    note(nvault, "2026-03-03", block(old))
    note(nvault, "2026-03-05", block(new))


@pytest.mark.parametrize(
    "subs",
    [
        "  - [x] accept\n  - [ ] reject",
        "  - [ ] accept\n  - [x] reject",
        "  - [x] accept — error: MECHANIC_MISSING\n  - [ ] reject",
        "  - [x] accept\n  - [x] reject",
    ],
)
def test_ticked_or_errored_not_ranked(nxt, nvault, subs):
    note(nvault, "2026-03-05", block(item("topic", "ai", subs)))
    assert nxt(f"--date={NOW}")[1]["options"] == []


def test_pending_still_ranked(nxt, nvault):
    note(nvault, "2026-03-05", block(item("topic", "ai")))
    assert len(review(nxt(f"--date={NOW}")[1])) == 1


def test_same_key_different_counts_one_option_newest(nxt, nvault):
    note(nvault, "2026-03-03", block(item("topic", "ai").replace("— 3", "— 3")))
    note(nvault, "2026-03-05", block(item("topic", "ai").replace("— 3", "— 5")))
    out = review(nxt(f"--date={NOW}")[1])
    assert len(out) == 1 and "2026-03-05" in out[0]["id"] and "5" in out[0]["text"]


def test_stale_pending_older_decided_newer_not_ranked(nxt, nvault):
    _old_new(nvault, item("topic", "ai"), item("topic", "ai", "  - accepted 2026-03-05"))
    assert nxt(f"--date={NOW}")[1]["options"] == []


def test_distinct_kinds_same_key_stay_separate(nxt, nvault):
    note(nvault, "2026-03-05", block(item("topic", "ai"), item("playbook", "ai")))
    assert len(review(nxt(f"--date={NOW}")[1])) == 2
