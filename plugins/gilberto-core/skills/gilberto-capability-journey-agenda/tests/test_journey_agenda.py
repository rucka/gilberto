import importlib.util
import os
import re
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parent.parent))
from _lib import frontmatter  # noqa: E402
from _lib.connector import ConnectorError  # noqa: E402

DAY = date(2026, 12, 12)
NOTE = "journey/2026/12/2026-12-12.md"
CAL = "https://calendar.example/work/"
PROFILE = "caldav:work"


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "journey").mkdir()
    template = tmp_path / "anatomy/templates/journey/day/day.md"
    template.parent.mkdir(parents=True)
    template.write_text('---\ntype: "journey-day"\ntopics: []\n---\n\n# My day\n\n## Briefing\n')
    return tmp_path


def refresh(vault, items, calendar=CAL, profile=PROFILE):
    spec = importlib.util.spec_from_file_location("journey_agenda", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.reconcile(str(vault), DAY, calendar, profile, items)


def event(uid, title, hour=9, calendar=CAL, profile=PROFILE):
    fm = dict(type="calendar-event", source=calendar, source_profile=profile, created=str(DAY),
              all_day=hour is None, start=str(DAY), end="2026-12-13")
    if hour is not None:
        fm.update(start=f"{DAY}T{hour:02}:00:00+01:00", end=f"{DAY}T{hour:02}:30:00+01:00")
    return {"id": uid, "markdown": frontmatter.dump(fm, title)}


def test_template_sorted_events_and_no_repeat_write(vault):
    items = [event("holiday", "Busy", None), event("a", "Standup"), event("b", "Standup", 11)]
    assert refresh(vault, items) is True
    note = vault / NOTE
    fm, body = frontmatter.parse(note.read_text())
    assert fm["type"] == "journey-day" and "# My day" in body
    assert body.index("## Agenda") < body.index("### Events") < body.index("All day")
    assert body.index("Busy") < body.index("09:00–09:30") < body.index("11:00–11:30")
    assert body.count("Standup") == 2
    os.utime(note, (1, 1))
    before = note.read_bytes(), note.stat().st_mtime_ns
    assert refresh(vault, items) is False
    assert (note.read_bytes(), note.stat().st_mtime_ns) == before


def test_add_missing_events_inside_agenda(vault):
    note = vault / NOTE
    note.parent.mkdir(parents=True)
    note.write_text("## Agenda\n\n### Tasks\n- [ ] Plan trip\n\n## Notes\n### Events\nUnrelated\n")
    refresh(vault, [event("a", "Workshop")])
    agenda, other = note.read_text().split("## Notes")
    assert agenda.count("## Agenda") == agenda.count("### Events") == 1
    assert agenda.index("### Events") < agenda.index("Workshop")
    assert "### Tasks\n- [ ] Plan trip" in agenda
    assert other == "\n### Events\nUnrelated\n"


def test_rename_move_cancel_and_clear_only_selected_snapshot(vault):
    note = vault / NOTE
    note.parent.mkdir(parents=True)
    manual = b"# Journal\r\n## Agenda\r\n### Events\r\n- 09:00 Manual  \r\n"
    rest = b"### Tasks\r\n- [ ] Task\r\n\r\n## Links\r\n[[personal]]"
    note.write_bytes(manual + rest)
    tomorrow = note.with_name("2026-12-13.md")
    tomorrow.write_bytes(manual)
    for profile, calendar, title in [
        ("google:work", CAL, "Google"),
        ("caldav:home", CAL, "Personal"),
        (PROFILE, CAL + "other/", "Team"),
    ]:
        refresh(vault, [event("a", title, calendar=calendar, profile=profile)], calendar, profile)
    refresh(vault, [event("a", "Original"), event("b", "Cancelled", 10)])
    assert "Cancelled" in note.read_text()
    refresh(vault, [event("a", "Renamed", 14)])
    text = note.read_text()
    assert "Original" not in text and "Cancelled" not in text
    assert text.count("Renamed") == 1 and "14:00–14:30" in text
    assert refresh(vault, []) is True
    after = note.read_bytes()
    assert b"Renamed" not in after
    assert all(after.count(name) == 1 for name in (b"Google", b"Personal", b"Team"))
    assert after.startswith(b"# Journal\r\n## Agenda\r\n### Events\r\n")
    assert b"- 09:00 Manual  \r\n" in after and after.endswith(rest)
    assert not re.search(rb"(?<!\r)\n", after)
    assert tomorrow.read_bytes() == manual
    assert refresh(vault, []) is False


def test_title_markup_cannot_create_links_or_html(vault):
    refresh(vault, [event("a", "[[private]] [click](file:///x) <b>hello</b>")])
    text = (vault / NOTE).read_text()
    assert "private" in text and "hello" in text
    assert "[[private]]" not in text and "[click](" not in text and "<b>" not in text


@pytest.mark.parametrize("damage", ["missing", "duplicate", "injected"])
def test_invalid_markers_do_not_modify_note(vault, damage):
    refresh(vault, [event("a", "Original")])
    note = vault / NOTE
    text = note.read_text()
    marker = re.search(r"<!--.*?-->", text).group()
    title = "Replacement"
    if damage == "injected":
        title += marker
    else:
        note.write_text(text.replace(marker, "" if damage == "missing" else marker + "\n" + marker, 1))
    before = note.read_bytes()
    with pytest.raises(ConnectorError) as err:
        refresh(vault, [event("a", title)])
    assert err.value.code == "provider" and note.read_bytes() == before


@pytest.mark.parametrize("existing", [True, False])
def test_failed_atomic_commit_leaves_vault_intact(vault, existing, monkeypatch):
    if existing:
        refresh(vault, [event("a", "Original")])

    def snapshot():
        return {p: p.read_bytes() if p.is_file() else None for p in vault.rglob("*")}

    def fail(source, destination):
        raise OSError("disk full")

    before = snapshot()
    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(ConnectorError) as err:
        refresh(vault, [event("a", "Replacement")])
    assert err.value.code == "provider" and snapshot() == before


@pytest.mark.parametrize("opening, closing", [
    (b"```markdown", b"```"),
    (b"  ~~~~md", b"  ~~~~~  "),
])
def test_fenced_example_is_preserved_when_adding_real_headings(vault, opening, closing):
    note = vault / NOTE
    note.parent.mkdir(parents=True)
    example = opening + b"\r\n## Agenda\r\n### Events\r\n" + closing + b"\r\n"
    note.write_bytes(example)
    items = [event("a", "Workshop")]
    assert refresh(vault, items)
    assert note.read_bytes().startswith(example + b"## Agenda\r\n### Events\r\n<!-- gilberto:agenda ")
    assert refresh(vault, items) is False


def test_fenced_boundaries_and_managed_examples_are_ignored(vault):
    note = vault / NOTE
    note.parent.mkdir(parents=True)
    intro = b"## Agenda\n````md\n```\n## Notes\n````\n### Events\n"
    note.write_bytes(intro)
    refresh(vault, [event("a", "Original")])
    block = note.read_bytes().removeprefix(intro)
    assert block.startswith(b"<!-- gilberto:agenda ")
    example = b"~~~\n### Tasks\n" + block + b"~~~\n"
    note.write_bytes(intro + example + block)
    refresh(vault, [event("a", "Updated")])
    assert note.read_bytes().startswith(intro + example)
    assert note.read_text().count("Original") == note.read_text().count("Updated") == 1


def test_unclosed_fence_cannot_swallow_new_headings(vault):
    note = vault / NOTE
    note.parent.mkdir(parents=True)
    example = b"```markdown\n## Agenda\n### Events\n"
    note.write_bytes(example)
    with pytest.raises(ConnectorError):
        refresh(vault, [event("a", "Workshop")])
    assert note.read_bytes() == example
