from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

SKILL = Path(__file__).resolve().parents[1]
ROME = ZoneInfo("Europe/Rome")
DAY = date(2026, 12, 12)
URL = "https://calendar.example/work/"


@pytest.fixture(autouse=True)
def skill_paths(monkeypatch):
    monkeypatch.syspath_prepend(str(SKILL.parents[2] / "gilberto-core/skills"))
    monkeypatch.syspath_prepend(str(SKILL))


def event(uid, *fields):
    return "\r\n".join(("BEGIN:VEVENT", f"UID:{uid}", "DTSTAMP:20261001T000000Z", *fields, "END:VEVENT"))


def calendar(*events):
    return "\r\n".join(("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Gilberto//EN", *events, "END:VCALENDAR", ""))


def read(*resources, day=DAY):
    from occurrences import normalize

    return normalize(list(resources), day, ROME, URL, "caldav:work")


def ranges(items):
    from _lib.frontmatter import parse

    entries = [parse(item["markdown"]) for item in items]
    return [(title.strip(), fm["start"], fm["end"], fm["all_day"]) for fm, title in entries]


@pytest.mark.parametrize("visibility", ["PRIVATE", "CONFIDENTIAL"])
def test_hidden_title_is_never_exported(visibility):
    items = read(calendar(event("hidden", "DTSTART:20261212T090000", "DURATION:PT1H",
                                f"CLASS:{visibility}", "SUMMARY:Hidden title")))
    assert ranges(items)[0][0] == "Busy"
    assert "Hidden title" not in str(items)


def test_local_overlap_provenance_and_order():
    from _lib.frontmatter import parse

    items = read(
        calendar(event("future", "DTSTART:20261212T230000Z", "DURATION:PT1H")),
        calendar(event("ny", "DTSTART;TZID=America/New_York:20261212T040000", "DURATION:PT1H", "SUMMARY:NY")),
        calendar(event("local", "DTSTART:20261212T093000", "DTEND:20261212T100000")),
        calendar(event("utc", "DTSTART:20261212T080000Z", "DURATION:PT30M", "SUMMARY:UTC")),
        calendar(event("past", "DTSTART:20261211T220000Z", "DTEND:20261211T230000Z")),
        calendar(event("night", "DTSTART:20261211T220000Z", "DTEND:20261211T233000Z", "SUMMARY:Night")),
    )
    assert ranges(items) == [
        ("Night", "2026-12-11T23:00:00+01:00", "2026-12-12T00:30:00+01:00", False),
        ("UTC", "2026-12-12T09:00:00+01:00", "2026-12-12T09:30:00+01:00", False),
        ("Busy", "2026-12-12T09:30:00+01:00", "2026-12-12T10:00:00+01:00", False),
        ("NY", "2026-12-12T10:00:00+01:00", "2026-12-12T11:00:00+01:00", False),
    ]
    for item in items:
        fm, _ = parse(item["markdown"])
        assert fm["type"] == "calendar-event" and fm["created"] == DAY.isoformat()
        assert fm["source"] == URL and fm["source_profile"] == "caldav:work"


def test_all_day_dates_preserve_exclusive_end():
    resource = calendar(event("trip", "DTSTART;VALUE=DATE:20261211", "DTEND;VALUE=DATE:20261213", "SUMMARY:Trip"))
    assert ranges(read(resource)) == [("Trip", "2026-12-11", "2026-12-13", True)]
    assert read(resource, day=date(2026, 12, 13)) == []


def test_fall_back_hour_is_ordered_by_instant_and_day_includes_last_hour():
    items = read(
        calendar(event("late", "DTSTART:20261025T223000Z", "DURATION:PT30M")),
        calendar(event("second", "DTSTART:20261025T011000Z", "DURATION:PT10M")),
        calendar(event("first", "DTSTART:20261025T004000Z", "DURATION:PT10M")),
        day=date(2026, 10, 25),
    )
    assert [start for _, start, _, _ in ranges(items)] == [
        "2026-10-25T02:40:00+02:00", "2026-10-25T02:10:00+01:00", "2026-10-25T23:30:00+01:00",
    ]


def test_identity_survives_rename_and_move_but_distinguishes_same_title():
    fields = ("DTSTART:20261212T090000", "DURATION:PT1H", "SUMMARY:Sync")
    first = calendar(event("one", *fields))
    second = calendar(event("two", *fields))
    items = read(first, second, first)
    assert len(items) == 2 and len({item["id"] for item in items}) == 2
    moved = calendar(event("one", "DTSTART:20261212T110000", "DURATION:PT1H", "SUMMARY:Renamed"))
    assert read(moved)[0]["id"] == read(first)[0]["id"]


def test_recurrence_exceptions_applied_before_filtering_keep_original_identity():
    master = event("series", "DTSTART:20261211T090000Z", "DURATION:PT1H", "RRULE:FREQ=DAILY;COUNT=3", "SUMMARY:Sync")
    moved = event("series", "RECURRENCE-ID:20261211T090000Z", "DTSTART:20261212T110000Z",
                  "DURATION:PT1H", "SUMMARY:Moved")
    cancelled = event("series", "RECURRENCE-ID:20261212T090000Z", "DTSTART:20261212T090000Z",
                      "DURATION:PT1H", "STATUS:CANCELLED")
    original = read(calendar(master), day=date(2026, 12, 11))[0]
    revised = calendar(master, moved)
    assert read(revised, day=date(2026, 12, 11)) == []
    items = read(revised)
    assert [title for title, *_ in ranges(items)] == ["Sync", "Moved"]
    assert items[0]["id"] != items[1]["id"] == original["id"]
    assert read(calendar(master, moved, cancelled)) == [items[1]]
    assert read(calendar(master.replace("END:VEVENT", "EXDATE:20261212T090000Z\r\nEND:VEVENT"))) == []


@pytest.mark.parametrize("bad", [
    "invalid calendar",
    calendar(event("broken", "DTSTART:not-a-date")),
    calendar(event("broken", "DTSTART:20261212T100000Z", "DTEND:20261212T090000Z")),
])
def test_invalid_resource_rejects_whole_snapshot(bad):
    from _lib.connector import ConnectorError

    with pytest.raises(ConnectorError) as error:
        read(calendar(event("ok", "DTSTART:20261212T090000Z", "DURATION:PT1H")), bad)
    assert error.value.code == "provider"


@pytest.mark.parametrize("day, expected", [
    (date(2026, 3, 29), "04:30:00+02:00"),
    (date(2026, 10, 25), "02:30:00+01:00"),
])
@pytest.mark.parametrize("tz", [";TZID=Europe/Rome", ""])
def test_elapsed_duration_crosses_dst(day, expected, tz):
    meeting = calendar(event("meeting", f"DTSTART{tz}:{day:%Y%m%d}T013000", "DURATION:PT2H"))
    assert ranges(read(meeting, day=day))[0][2] == f"{day}T{expected}"


def test_elapsed_hours_and_calendar_days_differ_before_overlap_filtering():
    start = "DTSTART;TZID=Europe/Rome:20260329T003000"
    hours = calendar(event("hours", start, "DURATION:PT24H"))
    days = calendar(event("days", start, "DURATION:P1D"))
    assert ranges(read(hours, day=date(2026, 3, 30)))[0][2] == "2026-03-30T01:30:00+02:00"
    assert ranges(read(days, day=date(2026, 3, 30)))[0][2] == "2026-03-30T00:30:00+02:00"
    overnight = calendar(event("overnight", start, "DURATION:PT23H"))
    assert ranges(read(overnight, day=date(2026, 3, 30)))[0][2] == "2026-03-30T00:30:00+02:00"
    fall = calendar(event("fall", "DTSTART;TZID=Europe/Rome:20261025T003000", "DURATION:PT24H"))
    assert read(fall, day=date(2026, 10, 26)) == []


@pytest.mark.parametrize("duration, period_end, expected_end, overlaps", [
    ("PT24H", "20260330T000000", "2026-03-30T00:00:00+02:00", False),
    ("PT1H", "PT24H", "2026-03-30T01:00:00+02:00", True),
])
@pytest.mark.parametrize("day", [date(2026, 3, 29), date(2026, 3, 30)])
def test_rdate_period_controls_end_and_overlap_across_dst(duration, period_end, expected_end, overlaps, day):
    meeting = calendar(event("series", "DTSTART:20260322T000000", f"DURATION:{duration}",
                             f"RDATE;VALUE=PERIOD:20260329T000000/{period_end}"))
    occurrence = ("Busy", "2026-03-29T00:00:00+01:00", expected_end, False)
    assert ranges(read(meeting, day=day)) == ([occurrence] if day.day == 29 or overlaps else [])


def test_long_rdate_period_can_outlast_the_master_across_dst():
    meeting = calendar(event("series", "DTSTART;TZID=Europe/Rome:20260322T000000", "DURATION:PT1H",
                             "RDATE;VALUE=PERIOD;TZID=Europe/Rome:20260328T000000/P1DT24H,20260329T000000/P1D"))
    assert ranges(read(meeting, day=date(2026, 3, 30))) == [
        ("Busy", "2026-03-28T00:00:00+01:00", "2026-03-30T01:00:00+02:00", False),
    ]


@pytest.mark.parametrize("length", ["DURATION:P1DT2H", "DTEND;TZID=Europe/Rome:20260328T033000"])
def test_recurrence_applies_days_then_elapsed_time_in_event_zone(length):
    from occurrences import normalize

    meeting = calendar(event("daily", "DTSTART;TZID=Europe/Rome:20260327T013000", length, "RRULE:FREQ=DAILY;COUNT=2"))
    items = normalize([meeting], date(2026, 3, 29), ZoneInfo("UTC"), URL, "caldav:work")
    assert ranges(items) == [("Busy", "2026-03-28T00:30:00+00:00", "2026-03-29T02:30:00+00:00", False)]
