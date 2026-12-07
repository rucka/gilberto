from st_helpers import PDF

REFRESH = "gilberto-capability-pulse-refresh-index"


def test_ac5_pulse_refresh_index_accepted_and_run_once_at_finish(root, item, run, playbook):
    playbook("pulse-ingested/core.md", [REFRESH])
    (root / "pulse/medical").mkdir()
    (root / "pulse/medical/m1.md").write_text("x\n")
    item("a.pdf", pillar="pulse", data=PDF)
    code, out = run("apply", "--file=pulse/a.pdf", "--topic=x", "--entity=x")
    assert (code, out["status"], out["errors"]) == (0, "ok", [])
    assert "m1" not in (root / "pulse/pulse.md").read_text() and not (root / "pulse/medical/medical.md").exists()
    code, out = run("finish")
    assert (code, out["status"], out["errors"]) == (0, "ok", [])
    assert "pulse/pulse.md" in out["written"] and "pulse/medical/medical.md" in out["written"]
    assert "[[pulse/medical/medical|medical]] (1)" in (root / "pulse/pulse.md").read_text()
