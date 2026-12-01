import json
from pathlib import Path

import pytest

from cap_helpers import CURSOR, DAY


def obs(tmp_path, *bullets, name="obs.txt"):
    p = tmp_path / name
    p.write_text("\n".join(bullets) + "\n")
    return f"--observations-file={p}"


def go(capture, tpath, to, *extra, **kw):
    return capture("write", f"--transcript={tpath}", f"--to={to}", *extra, **kw)


def cursor(root):
    return json.loads((root / CURSOR).read_text())


def test_new_block_in_new_journal_section(capture, cap_vault, tpath, tmp_path):
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "decided X", "- idea Y"))
    assert code == 0 and out["status"] == "ok" and out["written"] == [DAY, CURSOR]
    text = (cap_vault / DAY).read_text()
    assert text.endswith("## Journal\n\n<!-- gilberto:capture:sess-1 -->\n### 10:15\n- decided X\n- idea Y\n<!-- /gilberto:capture:sess-1 -->\n")
    assert "updated: \"2026-03-05\"" in text and cursor(cap_vault) == {"sess-1": 5}


def test_second_entry_same_block(capture, cap_vault, tpath, tmp_path):
    go(capture, tpath, 3, obs(tmp_path, "one"))
    go(capture, tpath, 5, obs(tmp_path, "two"), env={"GILBERTO_NOW": "2026-03-05T11:40:00"})
    text = (cap_vault / DAY).read_text()
    assert text.count("<!-- gilberto:capture:sess-1 -->") == 1
    assert "### 10:15\n- one\n\n### 11:40\n- two\n<!-- /gilberto" in text
    assert cursor(cap_vault) == {"sess-1": 5}


def test_empty_observations_only_cursor(capture, cap_vault, tpath, tmp_path, tree):
    before = tree(cap_vault)
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "  ", ""))
    assert code == 0 and out["written"] == [CURSOR]
    code, out, _ = go(capture, tpath, 7)
    assert tree(cap_vault).keys() - before.keys() == {"journey/.capture.json", "journey/.capture.lock"}
    assert cursor(cap_vault) == {"sess-1": 7}


def test_rest_of_note_byte_stable_existing_journal(capture, cap_vault, tpath, tmp_path):
    note = cap_vault / DAY
    note.parent.mkdir(parents=True)
    head = "---\ntype: day\nupdated: '2026-03-05'\n---\n\n# D\n\n## Briefing\n\nmine  \n\n## Journal\n\nuser line\n\n"
    tail = "## Links\n\n- [[a]]\n"
    note.write_text(head + tail)
    go(capture, tpath, 5, obs(tmp_path, "z"))
    text = note.read_text()
    assert text.startswith(head.replace("updated: '2026-03-05'", 'updated: "2026-03-05"').rstrip("\n").split("# D")[0])
    assert "## Briefing\n\nmine  \n\n## Journal\n\nuser line\n\n<!-- gilberto:capture:sess-1 -->" in text
    assert text.endswith("<!-- /gilberto:capture:sess-1 -->\n\n" + tail)


def test_other_session_block_untouched(capture, cap_vault, tpath, tmp_path):
    note = cap_vault / DAY
    note.parent.mkdir(parents=True)
    other = "<!-- gilberto:capture:o -->\n### 09:00\n- old\n<!-- /gilberto:capture:o -->"
    note.write_text(f"---\nupdated: '2026-03-05'\n---\n\n## Journal\n\n{other}\n")
    go(capture, tpath, 5, obs(tmp_path, "new"))
    assert other in note.read_text()


@pytest.mark.parametrize("body", [
    "<!-- gilberto:capture:sess-1 -->\n",
    "<!-- /gilberto:capture:sess-1 -->\n<!-- gilberto:capture:sess-1 -->\n",
    "<!-- gilberto:capture:sess-1 -->\n<!-- /gilberto:capture:sess-1 -->\n<!-- gilberto:capture:sess-1 -->\n<!-- /gilberto:capture:sess-1 -->\n",
])
def test_invalid_markers(capture, cap_vault, tpath, tmp_path, tree, body):
    note = cap_vault / DAY
    note.parent.mkdir(parents=True)
    note.write_text("---\nupdated: '2026-03-05'\n---\n\n## Journal\n\n" + body)
    before = tree(cap_vault)
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "x"))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INDEX"
    assert {k: v for k, v in tree(cap_vault).items() if "lock" not in k} == {k: v for k, v in before.items() if "lock" not in k}


def test_non_utf8_note(capture, cap_vault, tpath, tmp_path):
    note = cap_vault / DAY
    note.parent.mkdir(parents=True)
    note.write_bytes(b"---\n---\n\xff\xfe")
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "x"))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING" and not (cap_vault / CURSOR).exists()


def test_link_day_missing(capture, cap_vault, tpath, tmp_path):
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "x"), env={"GILBERTO_SKILLS_DIR": str(tmp_path / "none")})
    assert code == 1 and out["errors"][0]["code"] == "STEP_MISSING" and not (cap_vault / CURSOR).exists()


def test_link_day_fails(capture, cap_vault, tpath, tmp_path):
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "x"), env={"STUB_FAIL": "1"})
    assert code == 1 and out["errors"][0]["code"] == "STUB_BOOM" and not (cap_vault / CURSOR).exists()


def test_lock_held_skips(capture, cap_vault, tpath, tmp_path):
    import fcntl
    with open(cap_vault / "journey" / ".capture.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        code, out, _ = go(capture, tpath, 5, obs(tmp_path, "x"))
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == ["locked"]
    assert not (cap_vault / CURSOR).exists() and not (cap_vault / DAY).exists()


def test_write_failure_rolls_back(capture, cap_vault, tpath, tmp_path, monkeypatch):
    go(capture, tpath, 3, obs(tmp_path, "one"))
    before = (cap_vault / DAY).read_bytes(), (cap_vault / CURSOR).read_bytes()
    real = capture.mod.atomic_write.atomic_write

    def boom(path, data):
        if path.endswith(".capture.json"):
            raise OSError("disk")
        real(path, data)

    monkeypatch.setattr(capture.mod.atomic_write, "atomic_write", boom)
    code, out, _ = go(capture, tpath, 5, obs(tmp_path, "two"))
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED"
    assert ((cap_vault / DAY).read_bytes(), (cap_vault / CURSOR).read_bytes()) == before


def test_missing_transcript(capture, tmp_path):
    code, out, _ = capture("write", f"--transcript={tmp_path / 'nope'}", "--to=1")
    assert code == 1 and out["errors"][0]["code"] == "NOT_FOUND"
