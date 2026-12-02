import os
import subprocess
import sys

import pytest
from rf_helpers import DAY, E1, E2, SCRIPT

GOOD = f"Studied [[{E1}|one]] and [[{E2}]]."


def test_ac1_creates_day_note_then_fills_summary(rf_run, rf_vault, narrative):
    code, out = rf_run("day", "write", narrative(GOOD))
    assert code == 0 and out["status"] == "ok" and DAY in out["written"]
    t = (rf_vault / DAY).read_text()
    assert "<!-- gilberto:day-summary -->\n" + GOOD in t and t.index("## Summary") < t.index("gilberto:day-summary") < t.index("## Links")


def test_ac2_every_entity_cited_else_invalid_narrative(rf_run, rf_vault, narrative):
    rf_run("day", "prepare")
    before = (rf_vault / DAY).read_bytes()
    code, out = rf_run("day", "write", narrative(f"only [[{E1}|one]]"))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_NARRATIVE" and out["errors"][0]["missing"] == [E2]
    assert (rf_vault / DAY).read_bytes() == before


def test_prepare_lists_entities_journal_and_steps(rf_run, rf_vault):
    code, out = rf_run("day", "prepare")
    assert code == 0 and out["entities"] == [E1, E2] and out["unchanged"] is False
    assert [s["step"] for s in out["agentSteps"]] == ["gilberto-capability-intelligence-summarize", "gilberto-capability-intelligence-distill"]
    assert not any(s["installed"] for s in out["agentSteps"])
    assert "gilberto-capability-intelligence-summarize: STEP_MISSING" in out["skipped"]


def test_ac3_unchanged_is_idempotent_no_write(rf_run, rf_vault, narrative):
    rf_run("day", "write", narrative(GOOD))
    before = (rf_vault / DAY).read_bytes()
    code, out = rf_run("day", "write", narrative("different narrative never written"))
    assert code == 0 and "skipped (idempotent)" in out["skipped"] and DAY not in out["written"]
    assert (rf_vault / DAY).read_bytes() == before
    assert rf_run("day", "prepare")[1]["unchanged"] is True


def test_ac3_delta_rewrites_block_only(rf_run, rf_vault, narrative):
    rf_run("day", "write", narrative(GOOD))
    (rf_vault / (E1 + ".md")).write_text("---\ntype: note\nupdated: '2026-03-05'\n---\n\nchanged\n")
    assert rf_run("day", "prepare")[1]["unchanged"] is False
    code, out = rf_run("day", "write", narrative(GOOD + " Now changed."))
    assert code == 0 and DAY in out["written"]
    t = (rf_vault / DAY).read_text()
    assert t.count("<!-- gilberto:day-summary -->") == 1 and "Now changed." in t


def test_ac4_user_text_byte_stable(rf_run, rf_vault, narrative):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_text(p.read_text().replace("## Summary\n", "## Summary\n\nmy own thoughts  \n"))
    rf_run("day", "write", narrative(GOOD))
    mid = p.read_text()
    assert "my own thoughts  \n" in mid
    s, e = mid.index("<!-- gilberto:day-summary -->"), mid.index("<!-- /gilberto:day-summary -->") + len("<!-- /gilberto:day-summary -->")
    (rf_vault / (E2 + ".md")).write_text("changed")
    rf_run("day", "write", narrative(GOOD + " again"))
    after = p.read_text()
    s2, e2 = after.index("<!-- gilberto:day-summary -->"), after.index("<!-- /gilberto:day-summary -->") + len("<!-- /gilberto:day-summary -->")
    assert mid[:s] == after[:s2] and mid[e:] == after[e2:]


def test_empty_day_block(rf_run, rf_vault):
    code, out = rf_run("day", "write", env={"STUB_ENTITIES": ""})
    assert code == 0 and "<!-- gilberto:day-summary -->\n_no activity_\n" in (rf_vault / DAY).read_text()


def test_ac5_locked_loser_skips(rf_run, rf_vault):
    import fcntl

    with open(rf_vault / "journey" / ".reflect-day.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code, out = rf_run("day", "write")
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == ["skipped (locked)"]
    assert not (rf_vault / DAY).exists()


def test_ac5_second_run_same_day_one_consolidation(rf_run, rf_vault, narrative):
    _, a = rf_run("day", "write", narrative(GOOD))
    _, b = rf_run("day", "write", narrative(GOOD))
    assert DAY in a["written"] and DAY not in b["written"]


def test_unpaired_markers_invalid_index(rf_run, rf_vault, narrative):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_text(p.read_text() + "<!-- gilberto:day-summary -->\n")
    before = p.read_bytes()
    code, out = rf_run("day", "write", narrative(GOOD))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INDEX" and p.read_bytes() == before


def test_playbook_errors_write_nothing(rf_run, rf_vault):
    pb = rf_vault / "anatomy/playbooks/reflect/day/core.md"
    pb.write_text("no frontmatter")
    code, out = rf_run("day", "write")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PLAYBOOK" and not (rf_vault / DAY).exists()
    pb.unlink()
    code, out = rf_run("day", "write")
    assert code == 1 and out["errors"][0]["code"] == "NO_PLAYBOOK" and not (rf_vault / DAY).exists()


def test_playbook_contributors_merged_dupes_dropped(rf_run, rf_vault):
    (rf_vault / "anatomy/playbooks/reflect/day/p.md").write_text('---\nevent: "day"\ndispatch_to: ["gilberto-capability-journey-daily-link-day", "gilberto-extra"]\n---\n')
    code, out = rf_run("day", "prepare")
    assert [s["step"] for s in out["agentSteps"]][-1] == "gilberto-extra"
    assert len(out["agentSteps"]) == 3


def test_invalid_date(rf_run):
    code, out = rf_run("day", "prepare", "--date=2026-13-40")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_ac8_evolve_runs_after_summary(rf_run, rf_vault, narrative):
    rf_run("day", "write", narrative(GOOD))
    assert (rf_vault / "evolve.calls").read_text() == "x\n"
    rf_run("day", "write", narrative(GOOD))
    assert (rf_vault / "evolve.calls").read_text() == "x\nx\n"


def test_ac8_evolve_missing_skipped_logged(rf_run, rf_vault, rf_skills, narrative):
    import shutil

    shutil.rmtree(rf_skills / "x/skills/gilberto-capability-anatomy-evolution-check")
    code, out = rf_run("day", "write", narrative(GOOD))
    assert code == 0 and out["status"] == "ok" and "gilberto-capability-anatomy-evolution-check: STEP_MISSING" in out["skipped"]


def test_link_day_missing_without_note_errors(rf_run, rf_vault, rf_skills):
    import shutil

    shutil.rmtree(rf_skills / "x/skills/gilberto-capability-journey-daily-link-day")
    code, out = rf_run("day", "write")
    assert code == 1 and out["errors"][0]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("body", ["", "user text", "user text\n"])
def test_summary_section_edge_shapes(rf_run, rf_vault, narrative, body):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_text(f"---\ntype: journey-day\nupdated: '2026-03-05'\n---\n\n## Summary" + (f"\n{body}" if body else "") + "\n\n## Links\n\n<!-- gilberto:day-links -->\n<!-- /gilberto:day-links -->\n")
    code, _ = rf_run("day", "write", narrative(GOOD), env={"STUB_ENTITIES": ""})
    t = p.read_text()
    assert code == 0 and body in t and "## Links" in t and "<!-- /gilberto:day-summary -->" in t


def test_cli_entrypoint_subprocess(rf_vault, rf_skills):
    env = {**os.environ, "GILBERTO_ROOT": str(rf_vault), "GILBERTO_SKILLS_DIR": str(rf_skills), "GILBERTO_NOW": "2026-03-05T22:00:00", "STUB_ENTITIES": ""}
    r = subprocess.run([sys.executable, str(SCRIPT), "day", "write"], capture_output=True, text=True, env=env)
    assert r.returncode == 0 and DAY in r.stdout
