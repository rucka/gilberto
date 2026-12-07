import hashlib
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


CRLF_NOTE = "---\r\ntype: journey-day\r\n---\r\n\r\n# day\r\n\r\n## Summary\r\n\r\n## Links\r\n\r\n## Journal\r\n\r\n- decided X\r\n"


def _crlf_day(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_bytes(CRLF_NOTE.encode())
    return p


def test_ac3_crlf_journal_read(rf_run, rf_vault):
    _crlf_day(rf_run, rf_vault)
    code, out = rf_run("day", "prepare", env={"STUB_ENTITIES": ""})
    assert code == 0 and out["journal"] == "- decided X"


def _bare_lf(b):
    return b"\n" in b.replace(b"\r\n", b"")


def test_ac3_crlf_block_in_existing_summary_with_crlf(rf_run, rf_vault):
    p = _crlf_day(rf_run, rf_vault)
    code, _ = rf_run("day", "write", env={"STUB_ENTITIES": ""})
    b = p.read_bytes()
    close = b"<!-- /gilberto:day-summary -->"
    s, e = b.index(b"<!-- gilberto:day-summary -->"), b.index(close) + len(close)
    assert code == 0 and b.count(b"## Summary") == 1 and not _bare_lf(b)
    assert b[:s].endswith(b"## Summary\r\n\r\n") and b[e:].startswith(b"\r\n\r\n## Links")


def test_ac3_crlf_idempotent_rerun(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    fp = hashlib.sha256(b"- decided X").hexdigest()
    blk = f"<!-- gilberto:day-summary -->\r\n_no activity_\r\n<!-- gilberto:day-summary-state {fp} -->\r\n<!-- /gilberto:day-summary -->\r\n"
    p.write_bytes(CRLF_NOTE.replace("## Summary\r\n\r\n", "## Summary\r\n\r\n" + blk).encode())
    before = p.read_bytes()
    assert rf_run("day", "prepare", env={"STUB_ENTITIES": ""})[1]["unchanged"] is True
    code, out = rf_run("day", "write", env={"STUB_ENTITIES": ""})
    assert code == 0 and "skipped (idempotent)" in out["skipped"] and p.read_bytes() == before


STALE = "<!-- gilberto:day-summary -->\r\nold\r\n<!-- gilberto:day-summary-state " + "0" * 64 + " -->\r\n<!-- /gilberto:day-summary -->\r\n"
CRLF_FM = "---\r\ntype: journey-day\r\nupdated: 2026-03-01\r\n---\r\n\r\n# day\r\n\r\n"


def test_ac4_crlf_delta_rewrite_keeps_eol_and_outside_bytes(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    tail = "\r\n## Links\r\n\r\n## Journal\r\n\r\n- decided X\r\n"
    p.write_bytes((CRLF_FM + "## Summary\r\n\r\n" + STALE + tail).encode())
    code, _ = rf_run("day", "write", env={"STUB_ENTITIES": ""})
    b = p.read_bytes()
    s, e = b.index(b"<!-- gilberto:day-summary -->"), b.index(b"<!-- /gilberto:day-summary -->") + len(b"<!-- /gilberto:day-summary -->")
    assert code == 0 and b.count(b"## Summary") == 1 and b"old" not in b
    assert not _bare_lf(b[s:e]) and b[e:] == b"\r\n" + tail.encode()
    assert b[b.index(b"# day"):s] == b"# day\r\n\r\n## Summary\r\n\r\n"


def test_ac4_crlf_append_path_without_summary(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_bytes((CRLF_FM + "## Links\r\n\r\n## Journal\r\n\r\n- decided X\r\n").encode())
    code, _ = rf_run("day", "write", env={"STUB_ENTITIES": ""})
    b = p.read_bytes()
    assert code == 0 and b.count(b"## Summary") == 1 and b"<!-- gilberto:day-summary -->" in b
    assert not _bare_lf(b)


NOENT = {"STUB_ENTITIES": ""}


def _parity(rf_run, rf_vault, lf_note, narrative_lf=None, narrative_crlf=None):
    """CRLF note (and CRLF narrative) must yield exactly the LF result with every LF turned into CRLF."""
    rf_run("day", "prepare")
    p, nf = rf_vault / DAY, rf_vault / "n.md"
    args = ["day", "write"] + (["--narrative-file=" + str(nf)] if narrative_lf else [])
    out = []
    for note, nar in ((lf_note, narrative_lf), (lf_note.replace("\n", "\r\n"), narrative_crlf or narrative_lf)):
        p.write_bytes(note.encode())
        nar and nf.write_bytes(nar.encode())
        assert rf_run(*args, env=NOENT)[0] == 0
        out.append(p.read_bytes())
    assert out[1] == out[0].replace(b"\n", b"\r\n") and not _bare_lf(out[1])
    return out[1]


PARITY_HEAD = "---\ntype: journey-day\nupdated: '2026-03-05'\n---\n\n# day\n\n"
PARITY_TAIL = "\n\n## Links\n\n## Journal\n\n- decided X\n"


def test_ac4_crlf_prose_byte_stable(rf_run, rf_vault):
    prose = "my thoughts  \r\n"
    b = _parity(rf_run, rf_vault, PARITY_HEAD + "## Summary\n\nmy thoughts  " + PARITY_TAIL)
    p = rf_vault / DAY
    s, e = b.index(b"<!-- gilberto:day-summary -->"), b.index(b"<!-- /gilberto:day-summary -->")
    assert prose.encode() in b and b.count(b"## Summary") == 1 and b.index(prose.encode()) < s
    p.write_bytes(b.replace(b"decided X", b"decided Y"))
    assert rf_run("day", "write", env=NOENT)[0] == 0
    a = p.read_bytes()
    s2, e2 = a.index(b"<!-- gilberto:day-summary -->"), a.index(b"<!-- /gilberto:day-summary -->")
    assert b[:s] == a[:s2] and b[e:].replace(b"decided X", b"decided Y") == a[e2:] and not _bare_lf(a)


@pytest.mark.parametrize("nar", ["para one\n\npara two\n\n- item", "para one\r\n\r\npara two\r\n\r\n- item"])
def test_ac3_crlf_multiline_narrative(rf_run, rf_vault, nar):
    b = _parity(rf_run, rf_vault, PARITY_HEAD + "## Summary" + PARITY_TAIL, nar.replace("\r\n", "\n"), nar)
    assert b"-->\r\npara one\r\n\r\npara two\r\n\r\n- item\r\n<!-- gilberto:day-summary-state" in b


EOF_SHAPES = [
    "---\ntype: journey-day\n---\n\n## Summary",
    "---\ntype: journey-day\n---\n\n## Summary\n",
    "---\ntype: journey-day\n---\n\n## Summary\nuser text",
    "---\ntype: journey-day\n---\n\n## Summary\nuser text\n",
    "---\ntype: journey-day\n---\n\n# day",
    "---\ntype: journey-day\n---\n\n# day\n",
]


@pytest.mark.parametrize("note", EOF_SHAPES)
def test_ac4_crlf_eof_shapes(rf_run, rf_vault, note):
    b = _parity(rf_run, rf_vault, note)
    assert b.count(b"## Summary") == 1 and b"<!-- gilberto:day-summary -->" in b
    assert (b"user text" in b) == ("user text" in note)


def test_ac4_crlf_mixed_note_eol_rule(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    head = "---\ntype: journey-day\nupdated: 2026-03-01\n---\n\n# day\n\n## Summary\n\n"
    tail = "\n## Journal\n\n- decided X\r\n"
    p.write_bytes((head + STALE.replace("\r\n", "\n") + tail).encode())
    assert rf_run("day", "write", env=NOENT)[0] == 0
    b = p.read_bytes()
    close = b"<!-- /gilberto:day-summary -->"
    s, e = b.index(b"<!-- gilberto:day-summary -->"), b.index(close) + len(close)
    assert b.count(b"## Summary") == 1 and b"\r\n" in b[s:e] and not _bare_lf(b[s:e])
    assert b[e:] == b"\n" + tail.encode() and b[:s].replace(b'updated: "2026-03-05"', b"updated: 2026-03-01") == head.encode()


def test_ac3_crlf_multiline_journal_round_trip(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_bytes(CRLF_NOTE.replace("- decided X\r\n", "- a\r\n- b\r\n").encode())
    assert rf_run("day", "prepare", env=NOENT)[1]["journal"] == "- a\n- b"
    assert rf_run("day", "write", env=NOENT)[0] == 0
    before = p.read_bytes()
    code, out = rf_run("day", "prepare", env=NOENT)
    assert code == 0 and out["unchanged"] is True and out["journal"] == "- a\n- b"
    code, out = rf_run("day", "write", env=NOENT)
    assert code == 0 and "skipped (idempotent)" in out["skipped"] and p.read_bytes() == before


def test_journal_text_returned_by_prepare(rf_run, rf_vault):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_text(p.read_text() + "\n## Journal\n\n- shipped Y\n")
    code, out = rf_run("day", "prepare")
    assert code == 0 and out["journal"] == "- shipped Y"


def test_journal_only_delta_rewrites_block(rf_run, rf_vault, narrative):
    rf_run("day", "prepare")
    p = rf_vault / DAY
    p.write_text(p.read_text() + "\n## Journal\n\n- morning\n")
    assert rf_run("day", "write", narrative(GOOD))[0] == 0
    assert rf_run("day", "prepare")[1]["unchanged"] is True
    p.write_text(p.read_text() + "- afternoon\n")
    code, out = rf_run("day", "prepare")
    assert code == 0 and out["unchanged"] is False and out["journal"] == "- morning\n- afternoon"
    code, out = rf_run("day", "write", narrative(GOOD + " Afternoon."))
    assert code == 0 and DAY in out["written"] and "skipped (idempotent)" not in out["skipped"]
    t = p.read_text()
    assert t.count("<!-- gilberto:day-summary -->") == 1 and "Afternoon." in t and t.endswith("- morning\n- afternoon\n")
