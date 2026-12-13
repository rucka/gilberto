import pytest

from surface_helpers import END, NOTE, START, note_rel, put

D = "--date=2026-07-10"


def body(svault, text="Narrative with [[intelligence/ai/x]]\n"):
    return str(put(svault.parent, "body.md", text))


def note(svault):
    return (svault / note_rel()).read_bytes().decode("utf-8")


def test_section_missing_appended(surface, svault):
    code, out, _ = surface("write", D, f"--body={body(svault)}")
    assert code == 0 and out["written"] == [note_rel()]
    t = note(svault)
    assert t.startswith(NOTE.split("updated:")[0]) and "## Summary\n\nreflect text\n\n## Tasks\n\n- t\n" in t
    assert t.endswith(f"## Briefing\n\n{START}\nNarrative with [[intelligence/ai/x]]\n{END}\n")


def test_section_present_without_block(surface, svault):
    put(svault, note_rel(), NOTE.replace("## Tasks", "## Briefing\n\nmanual\n\n## Tasks"))
    surface("write", D, f"--body={body(svault)}")
    assert f"## Briefing\n\nmanual\n\n{START}\nNarrative with [[intelligence/ai/x]]\n{END}\n\n## Tasks" in note(svault)


def test_existing_block_replaced_other_bytes_stable(surface, svault):
    old = NOTE.replace("## Tasks", f"## Briefing\n\n{START}\nOLD\n{END}\n\n## Tasks")
    put(svault, note_rel(), old)
    surface("write", D, f"--body={body(svault, 'NEW')}")
    new = note(svault)
    assert new.replace("NEW", "OLD").replace('updated: "2026-07-10"', "updated: '2026-07-10'") == old


def test_updated_bumped(surface, svault):
    put(svault, note_rel(), NOTE.replace("updated: '2026-07-10'", "updated: '2026-07-01'"))
    surface("write", D, f"--body={body(svault)}")
    assert 'updated: "2026-07-10"' in note(svault)


def test_plan_after_write_skips_and_rewrite_ok(surface, svault):
    surface("write", D, f"--body={body(svault)}")
    assert surface("plan", D)[1]["status"] == "skipped (idempotent)"
    assert surface("write", D, f"--body={body(svault, 'again')}")[0] == 0
    assert "again" in note(svault)


def test_crlf_preserved(surface, svault):
    put(svault, note_rel(), NOTE.replace("\n", "\r\n"))
    surface("write", D, f"--body={body(svault)}")
    assert "\r\n" in note(svault) and "\n" not in note(svault).replace("\r\n", "")


def test_note_missing(surface, svault, tree):
    before = tree(svault)
    code, out, _ = surface("write", "--date=2026-07-11", f"--body={body(svault)}")
    assert code == 1 and out["errors"][0]["code"] == "NOTE_NOT_FOUND" and tree(svault) == before


def test_invalid_markers_nothing_written(surface, svault):
    put(svault, note_rel(), NOTE + f"\n{END}\n")
    before = note(svault)
    code, out, _ = surface("write", D, f"--body={body(svault)}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_BRIEFING" and note(svault) == before


def test_non_utf8_note(surface, svault):
    (svault / note_rel()).write_bytes(b"\xff\xfe")
    assert surface("write", D, f"--body={body(svault)}")[1]["errors"][0]["code"] == "INVALID_ENCODING"


@pytest.mark.parametrize("argv", [("--date=bad",), ("--bogus",), ("--body=/nonexistent/x",), ()])
def test_invalid_args(surface, svault, argv):
    base = [] if any(a.startswith("--date") for a in argv) else [D]
    if not any(a.startswith("--body") for a in argv) and argv:
        base.append(f"--body={body(svault)}")
    code, out, _ = surface("write", *base, *argv)
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_body_empty_or_with_markers_rejected(surface, svault):
    for text in ("  \n", f"x {START} y"):
        assert surface("write", D, f"--body={body(svault, text)}")[1]["errors"][0]["code"] == "INVALID_ARGS"


def test_body_non_utf8(surface, svault):
    p = svault.parent / "b.bin"
    p.write_bytes(b"\xff\xfe")
    assert surface("write", D, f"--body={p}")[1]["errors"][0]["code"] == "INVALID_ARGS"


def test_write_failure_rolls_back(surface, svault, monkeypatch):
    before = note(svault)

    def boom(path, data):
        raise OSError("disk")

    monkeypatch.setattr("_lib.atomic_write.atomic_write", boom)
    code, out, _ = surface("write", D, f"--body={body(svault)}")
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and note(svault) == before
