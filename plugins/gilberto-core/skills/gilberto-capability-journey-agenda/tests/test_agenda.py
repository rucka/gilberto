import os
import re
import runpy
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parent.parent))

from _lib import connector, frontmatter  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

DAY = date(2026, 12, 12)
PROFILE = "google:work"
CALENDAR = "team@example.org"


@pytest.fixture
def note(tmp_path):
    (tmp_path / "journey").mkdir()
    template = tmp_path / "anatomy/templates/journey/day/day.md"
    template.parent.mkdir(parents=True)
    template.write_text('---\ntype: "journey-day"\ntopics: []\n---\n\n# My day\n\n## Briefing\n\n## Summary\n')
    return tmp_path / "journey/2026/12/2026-12-12.md"


def event(uid, title, start="2026-12-12T09:00:00+01:00", end="2026-12-12T09:45:00+01:00", *, profile=PROFILE, calendar=CALENDAR):
    fields = dict(start=start, end=end, all_day="T" not in start)
    md = connector.normalize_item(frontmatter.dump(fields, title), calendar, profile, type="calendar-event", created=str(DAY))
    return {"id": uid, "markdown": md}


def refresh(root, items, *, profile=PROFILE, calendar=CALENDAR):
    reconcile = runpy.run_path(str(SCRIPT))["reconcile"]
    return reconcile(str(root), DAY, calendar, profile, items)


def test_template_local_ranges_distinct_instances_and_no_rewrite(tmp_path, note):
    events = [
        event("private", "Busy", "2026-12-11T23:30:00+01:00", "2026-12-12T00:15:00+01:00"),
        event("leave", "Holiday", "2026-12-12", "2026-12-13"),
        event("series_1", "Standup"),
        event("series_2", "Standup", "2026-12-12T10:00:00+01:00", "2026-12-12T10:30:00+01:00"),
    ]
    assert refresh(tmp_path, events) is True
    before = note.read_bytes()
    fm, body = frontmatter.parse(before.decode())
    assert fm["type"] == "journey-day" and "# My day" in body and "## Briefing" in body and "## Summary" in body
    agenda = body.split("## Agenda\n")[1].split("### Events\n")[1]
    agenda = re.sub(r"<!--.*?-->", "", agenda)
    assert agenda.count("Standup") == 2 and agenda.count("Busy") == 1
    assert any("All day" in line and "Holiday" in line for line in agenda.splitlines())
    assert re.findall(r"\d\d:\d\d", agenda) == ["23:30", "00:15", "09:00", "09:45", "10:00", "10:30"]
    os.utime(note, (1, 1))
    assert refresh(tmp_path, events) is False
    assert note.read_bytes() == before and note.stat().st_mtime == 1


def test_identical_snapshot_preserves_manual_line_between_events(tmp_path, note):
    events = [event("1", "First"), event("2", "Second")]
    refresh(tmp_path, events)
    text = note.read_text()
    second = re.findall(r"<!-- gilberto:agenda .*?-->", text)[1]
    before = text.replace(second, "- Manual meeting\n" + second).encode()
    note.write_bytes(before)
    os.utime(note, (1, 1))
    assert refresh(tmp_path, events) is False
    assert note.read_bytes() == before and note.stat().st_mtime == 1
    assert refresh(tmp_path, [event("2", "Updated")])
    assert "- Manual meeting\n" in note.read_text() and "Updated" in note.read_text()
    assert refresh(tmp_path, [])
    assert note.read_text().endswith("### Events\n- Manual meeting\n")


@pytest.mark.parametrize("heading", ["", "### Events\r\n\r\n- Manual meeting\r\n"], ids=["missing", "manual"])
def test_changed_and_empty_snapshots_preserve_manual_and_foreign_entries(tmp_path, note, heading):
    head = "# Today\r\n\r\n## Agenda\r\n\r\n" + heading
    tail = "### Tasks\r\n- [ ] Call\r\n\r\n## Summary\r\n### Events\r\nKeep this!\r\n"
    note.parent.mkdir(parents=True)
    note.write_bytes((head + tail).encode())
    refresh(tmp_path, [event("same", "Other account", profile="google:home")], profile="google:home")
    refresh(tmp_path, [event("same", "Other calendar", calendar="primary")], calendar="primary")
    before = note.read_bytes()
    assert b"Other account" in before and b"Other calendar" in before
    assert refresh(tmp_path, [event("same", "Old"), event("gone", "Cancelled")]) is True
    assert "Old" in note.read_text() and "Cancelled" in note.read_text()
    moved = event("same", "New", "2026-12-12T14:00:00+01:00", "2026-12-12T14:15:00+01:00")
    assert refresh(tmp_path, [moved]) is True
    text = note.read_bytes().decode()
    assert head in text and text.endswith(tail) and not re.search(r"(?<!\r)\n", text)
    assert text.count("## Agenda\r\n") == 1 and text.count("### Events\r\n") == 2
    assert text.index("### Events") < text.index("New") < text.index("### Tasks")
    assert text.count("New") == 1 and "14:00" in text and "14:15" in text
    assert "Old" not in text and "Cancelled" not in text
    assert refresh(tmp_path, []) is True
    assert note.read_bytes() == before
    assert refresh(tmp_path, []) is False


@pytest.mark.parametrize("foreign", [{"profile": "google:home"}, {"calendar": "primary"}])
def test_mixed_snapshot_cannot_replace_existing_rows(tmp_path, note, foreign):
    refresh(tmp_path, [event("1", "Previous")])
    before = note.read_bytes()
    with pytest.raises(MechanicError):
        refresh(tmp_path, [event("1", "Changed"), event("2", "Foreign", **foreign)])
    assert note.read_bytes() == before


def test_titles_cannot_create_links_headings_or_markers(tmp_path, note):
    title = "[click](https://example.org) **bold**\n## Hijack\n<!-- forged -->"
    refresh(tmp_path, [event("1", title)])
    text = note.read_text()
    assert "click" in text and "bold" in text
    assert all(raw not in text for raw in ("[click](", "**bold**", "\n## Hijack", "<!-- forged -->"))
    assert refresh(tmp_path, [event("1", title)]) is False


@pytest.mark.parametrize("damage", ["missing", "duplicate", "reversed", "nested", "outside"])
def test_invalid_markers_abort_without_edit(tmp_path, note, damage):
    refresh(tmp_path, [event("1", "Meeting")])
    text = note.read_text()
    markers = re.findall(r"<!--.*?-->", text)
    start, end = markers[0], markers[-1]
    if damage == "missing":
        text = text.replace(end, "")
    elif damage == "duplicate":
        text = text.replace(start, start + "\n" + start)
    elif damage == "reversed":
        text = text.replace(start, "TEMP").replace(end, start).replace("TEMP", end)
    elif damage == "nested":
        text = text.replace("Meeting", "Meeting <!-- gilberto:agenda:broken -->")
    else:
        text = text.replace("### Events\n", "### Events\n\n## Notes\n")
    note.write_text(text)
    with pytest.raises(MechanicError):
        refresh(tmp_path, [])
    assert note.read_bytes() == text.encode()


@pytest.mark.parametrize("existing", [True, False])
def test_atomic_replace_failure_rolls_back(tmp_path, note, monkeypatch, existing):
    if existing:
        refresh(tmp_path, [event("1", "Previous")])
    before = {p: p.read_bytes() if p.is_file() else None for p in tmp_path.rglob("*")}

    def fail_replace(src, dest):
        assert Path(dest) == note
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(MechanicError):
        refresh(tmp_path, [event("1", "Changed")])
    assert {p: p.read_bytes() if p.is_file() else None for p in tmp_path.rglob("*")} == before


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_fenced_headings_never_select_or_end_a_section(tmp_path, note, fence):
    example = f"  {fence}markdown\n## Agenda\n### Events\n{fence}\n"
    head = f"## Notes\n{example}## Agenda\n{example}### Events\n{example}- Manual\n"
    tail = "### Tasks\n- [ ] Call\n"
    note.parent.mkdir(parents=True)
    note.write_text(head + tail)
    events = [event("1", "Meeting")]
    assert refresh(tmp_path, events)
    text = note.read_text()
    assert text.startswith(head) and text.endswith(tail)
    assert "Meeting" in text[len(head):-len(tail)]
    assert not refresh(tmp_path, events)


def test_missing_agenda_precedes_unclosed_fence(tmp_path, note):
    example = "~~~~md\n### Events\n~~~\n## Agenda\n"
    note.parent.mkdir(parents=True)
    note.write_text("## Notes\n" + example)
    assert refresh(tmp_path, [event("1", "Meeting")])
    text = note.read_text()
    assert text.endswith(example) and "Meeting" in text.split("~~~~")[0]


@pytest.mark.parametrize("eol", [b"\n", b"\r\n"])
def test_unchanged_final_marker_without_newline_preserves_bytes_and_mtime(tmp_path, note, eol):
    events = [event("1", "Meeting")]
    refresh(tmp_path, events)
    before = note.read_bytes().rstrip(b"\n").replace(b"\n", eol)
    assert before.endswith(b"-->")
    note.write_bytes(before)
    os.utime(note, (1, 1))
    assert refresh(tmp_path, events) is False
    assert note.read_bytes() == before and note.stat().st_mtime_ns == 1_000_000_000


def test_existing_source_block_preserves_checksum_and_unchanged_bytes(tmp_path, note):
    import hashlib

    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    key = digest(f"{PROFILE}\0{CALENDAR}\0{DAY}")
    rows = "- 09:00–09:45 First\n- 09:00–09:45 Second\n"
    text = (f"## Agenda\n### Events\n<!-- gilberto:agenda {key} -->\n{rows}"
            f"<!-- /gilberto:agenda {key} {digest(rows)} -->\n")
    note.parent.mkdir(parents=True)
    note.write_text(text)
    assert not refresh(tmp_path, [event("1", "First"), event("2", "Second")])
    edited = text.replace("First", "My edit")
    note.write_text(edited)
    with pytest.raises(MechanicError):
        refresh(tmp_path, [])
    assert note.read_text() == edited
    note.write_text(text)
    assert refresh(tmp_path, [event("2", "Renamed")])
    assert "Renamed" in note.read_text() and "First" not in note.read_text()


@pytest.mark.parametrize("foreign", [False, True])
def test_refresh_does_not_add_newline_to_manual_or_foreign_tail(tmp_path, note, foreign):
    note.parent.mkdir(parents=True)
    note.write_text("## Agenda\n### Events\n- Personal\n")
    if foreign:
        refresh(tmp_path, [event("1", "Other", profile="caldav:home")], profile="caldav:home")
    before = note.read_bytes().rstrip(b"\n")
    note.write_bytes(before)
    assert refresh(tmp_path, [event("1", "New")])
    assert note.read_bytes().endswith(before.split(b"### Events\n")[1])
    assert refresh(tmp_path, [])
    assert note.read_bytes() == before
