import json
import runpy
import sys
from datetime import date, datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

SKILL = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 12)
ROME = ZoneInfo("Europe/Rome")
CALENDAR = "team@example.org"
SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
PRIVATE = "synthetic-private-value"


class RefreshError(Exception):
    pass


class HttpError(Exception):
    def __init__(self, status, reason="forbidden"):
        super().__init__(PRIVATE)
        self.resp = SimpleNamespace(status=status)
        self.content = json.dumps({"error": {"errors": [{"reason": reason}], "message": PRIVATE}}).encode()


class Calendar:
    def __init__(self):
        self.secret = dict(client_id="work", client_secret=PRIVATE, refresh_token=PRIVATE, scopes=[SCOPE])
        self.calls = []
        self.pages = []

    def get_secret(self, provider, profile):
        assert (provider, profile) == ("google", "work")
        return json.dumps(self.secret)

    def from_authorized_user_info(self, info, scopes=None):
        assert info == self.secret
        assert list(scopes or info["scopes"]) == [SCOPE]
        return self

    def build(self, serviceName, version, *, credentials, **kwargs):
        assert (serviceName, version, credentials) == ("calendar", "v3", self)
        return self

    def events(self):
        return self

    def list(self, **params):
        assert params["calendarId"] == CALENDAR and params["singleEvents"] is True
        self.calls.append(params)
        return self

    def execute(self, **kwargs):
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page

    def read(self, day=DAY):
        reader = runpy.run_path(str(SKILL / "script.py"))
        return reader["read_day"]("google:work", CALENDAR, day, ROME)


@pytest.fixture
def calendar(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(SKILL.parents[2] / "gilberto-core/skills"))
    monkeypatch.setenv("HOME", str(tmp_path))
    from _lib import connector, secrets

    cal = Calendar()
    monkeypatch.setattr(secrets, "get", cal.get_secret)
    monkeypatch.setattr(connector, "retry", partial(connector.retry, sleep=lambda _: None))
    for package, children in {
        "gcalcli": {"auth": SimpleNamespace(Credentials=cal)},
        "googleapiclient": {"discovery": SimpleNamespace(build=cal.build), "errors": SimpleNamespace(HttpError=HttpError)},
        "google": {"auth": SimpleNamespace(exceptions=SimpleNamespace(RefreshError=RefreshError))},
    }.items():
        monkeypatch.setitem(sys.modules, package, SimpleNamespace(**children))
        for name, module in children.items():
            monkeypatch.setitem(sys.modules, f"{package}.{name}", module)
    monkeypatch.setitem(sys.modules, "google.auth.exceptions", sys.modules["google.auth"].exceptions)
    return cal


def event(uid, start="2026-12-12T08:00:00Z", end="2026-12-12T09:00:00Z"):
    return dict(id=uid, summary="Review", start={"dateTime": start}, end={"dateTime": end})


def test_complete_snapshot_preserves_distinct_occurrences(calendar):
    from _lib import frontmatter

    first = dict(event("series_1"), recurringEventId="series", description=PRIVATE)
    second = dict(event("series_2"), recurringEventId="series")
    calendar.pages = [
        {"items": [first], "nextPageToken": "more"},
        {"items": [first, second, {"status": "cancelled", "id": "cancelled"}]},
    ]
    snapshot = calendar.read()
    assert [call.get("pageToken") for call in calendar.calls] == [None, "more"]
    assert len(snapshot) == 2 and {item["id"] for item in snapshot} == {"series_1", "series_2"}
    assert PRIVATE not in str(snapshot)
    for item in snapshot:
        assert set(item) == {"id", "markdown"}
        fm, _ = frontmatter.parse(item["markdown"])
        assert fm["type"] and fm["source"] and fm["created"]
        assert fm["source_profile"] == "google:work" and fm["calendar"] == CALENDAR
        assert fm["title"] == "Review" and fm["all_day"] is False
        assert datetime.fromisoformat(fm["start"]) == datetime(2026, 12, 12, 9, tzinfo=ROME)
        assert datetime.fromisoformat(fm["end"]) == datetime(2026, 12, 12, 10, tzinfo=ROME)


def test_exclusive_midnights_and_hidden_all_day(calendar):
    from _lib import frontmatter

    calendar.pages = [{"items": [
        event("before", "2026-12-11T21:00:00Z", "2026-12-11T23:00:00Z"),
        event("overnight", "2026-12-11T22:00:00Z", "2026-12-11T23:30:00Z"),
        event("after", "2026-12-12T23:00:00Z", "2026-12-13T00:00:00Z"),
        {"id": "holiday", "start": {"date": "2026-12-11"}, "end": {"date": "2026-12-13"}},
    ]}]
    items = {item["id"]: frontmatter.parse(item["markdown"])[0] for item in calendar.read()}
    assert items.keys() == {"overnight", "holiday"}
    holiday = items["holiday"]
    assert holiday["title"] == "Busy" and holiday["all_day"] is True
    assert (holiday["start"], holiday["end"]) == ("2026-12-11", "2026-12-13")


@pytest.mark.parametrize("day, start, end", [
    (date(2026, 3, 29), "2026-03-28T23:00:00Z", "2026-03-29T22:00:00Z"),
    (date(2026, 10, 25), "2026-10-24T22:00:00Z", "2026-10-25T23:00:00Z"),
])
def test_local_day_across_dst(calendar, day, start, end):
    calendar.pages = [HttpError(503), {"items": []}]
    assert calendar.read(day) == []
    first, retry = calendar.calls
    assert first == retry
    assert datetime.fromisoformat(first["timeMin"]) == datetime.fromisoformat(start)
    assert datetime.fromisoformat(first["timeMax"]) == datetime.fromisoformat(end)


@pytest.mark.parametrize("failure, code, attempts", [
    (RefreshError(PRIVATE), "auth", 1),
    (HttpError(401), "auth", 1),
    (HttpError(403), "auth", 1),
    (HttpError(404), "not-found", 1),
    (HttpError(429), "rate-limit", 3),
    (HttpError(403, "userRateLimitExceeded"), "rate-limit", 3),
    (HttpError(503), "provider", 3),
    (OSError(PRIVATE), "provider", 3),
    ({}, "provider", 1),
    ({"items": [{"id": "broken"}]}, "provider", 1),
    ({"items": [event("bad", end="2026-12-12T07:00:00Z")]}, "provider", 1),
    ({"items": [], "nextPageToken": "more"}, "provider", 1),
])
def test_incomplete_page_never_returns_partial_snapshot(calendar, capsys, failure, code, attempts):
    from _lib.connector import ConnectorError

    calendar.pages = [{"items": [event("first")], "nextPageToken": "more"}] + [failure] * attempts
    with pytest.raises(ConnectorError) as error:
        calendar.read()
    assert error.value.code == code and error.value.extra
    assert [call.get("pageToken") for call in calendar.calls] == [None] + ["more"] * attempts
    assert PRIVATE not in str(error.value.as_dict()) + str(capsys.readouterr())


def test_rejects_broad_calendar_consent_before_read(calendar):
    from _lib.connector import ConnectorError

    calendar.secret["scopes"] = ["https://www.googleapis.com/auth/calendar"]
    with pytest.raises(ConnectorError) as error:
        calendar.read()
    assert error.value.code == "auth" and not calendar.calls
