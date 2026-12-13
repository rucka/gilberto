import pytest

from test_channel import CH, IDS, ChannelYtdlp


@pytest.fixture
def seeded(mod, run):
    def go(**kw):
        mod._runner = ChannelYtdlp(ids=IDS[:4])
        assert run(f"--url={CH}", "--max=4")[0] == 0
        mod._runner = ChannelYtdlp(ids=IDS, **kw)

    return go


# r0-1 row W1 — history + the only attempted (unseen) video fails -> exit 1, first error
def test_seen_history_all_attempted_failing_exit_1(seeded, run):
    seeded(bad=[IDS[4]])
    code, out, _ = run(f"--url={CH}")
    assert code == 1 and out["errors"][0]["code"] == "not-found", (code, out)


# r0-1 row W2 — budget stops the loop after only failures, with history -> exit 1
def test_seen_history_budget_after_only_failures_exit_1(mod, seeded, run):
    seeded()
    mod._runner = ChannelYtdlp(ids=["vid00000006", "vid00000007", *IDS[:4]], bad=["vid00000006", "vid00000007"])
    t = iter([0, 0, 100, 100, 100])
    mod._clock = lambda: next(t)
    code, out, _ = run(f"--url={CH}")
    assert code == 1 and out["errors"][0]["code"] == "not-found", (code, out)


# r0-1 row C1 — history + the unseen video succeeds -> exit 0 with it
def test_seen_history_unseen_succeeds_control(seeded, run):
    seeded()
    code, out, _ = run(f"--url={CH}")
    assert code == 0 and [i["id"] for i in out["items"]] == IDS[4:]


# r0-1 row C2 — nothing unseen, nothing attempted -> exit 0 empty (no error)
def test_all_seen_nothing_attempted_control(seeded, run):
    seeded()
    run(f"--url={CH}")
    code, out, _ = run(f"--url={CH}")
    assert code == 0 and out == {"items": []}


# r0-1 row C3 — one attempted fails, another succeeds -> exit 0, success only
def test_partial_failure_control(seeded, run):
    seeded(bad=[IDS[4]])
    code, out, _ = run(f"--url={CH}", "--force", "--max=5")
    assert code == 0 and IDS[4] not in [i["id"] for i in out["items"]] and out["items"]


# r0-1 row C4 — attempted success without new item (file kept, state lost) + another attempted fails -> exit 0 empty
def test_attempted_success_without_items_control(mod, root, run):
    mod._runner = ChannelYtdlp(ids=IDS[:1])
    assert run(f"--url={CH}", "--max=1")[0] == 0
    (root / "_ingest" / ".youtube-read" / "_state.json").unlink()
    mod._runner = ChannelYtdlp(ids=["vid00000009", IDS[0]], bad=["vid00000009"])
    code, out, _ = run(f"--url={CH}")
    assert code == 0 and out == {"items": []}, (code, out)
