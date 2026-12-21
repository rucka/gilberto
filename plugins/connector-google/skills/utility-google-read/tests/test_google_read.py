import json
import os
import runpy
import subprocess
import sys
from datetime import date, datetime, timedelta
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
        self.token_scope = self.granted_scopes = None

    def get_secret(self, provider, profile):
        assert (provider, profile) == ("google", "work")
        return json.dumps(self.secret)

    def from_authorized_user_info(self, info, scopes=None):
        assert info == self.secret
        assert list(scopes or info["scopes"]) == [SCOPE]
        return self

    def refresh(self, request):
        self.granted_scopes = None if self.token_scope is None else self.token_scope.split()

    def build(self, serviceName, version, *, credentials, **kwargs):
        assert (serviceName, version, credentials) == ("calendar", "v3", self)
        return self

    def events(self):
        return self

    def list(self, **params):
        assert params["calendarId"] == CALENDAR and params["singleEvents"] is True
        self.params = params
        return self

    def execute(self, **kwargs):
        self.refresh(None)  # google-auth refreshes in before_request, ahead of the API call
        self.calls.append(dict(self.params))
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page

    def read(self, day=DAY, zone=ROME):
        reader = runpy.run_path(str(SKILL / "script.py"))
        return reader["read_day"]("google:work", CALENDAR, day, zone)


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
    lower, upper = datetime.fromisoformat(start), datetime.fromisoformat(end)
    before = (lower - timedelta(hours=1)).isoformat()
    after = (upper + timedelta(hours=1)).isoformat()
    calendar.pages = [HttpError(503), {"items": [
        event("before", before, start),
        event("first", start, (lower + timedelta(minutes=1)).isoformat()),
        event("last", (upper - timedelta(minutes=1)).isoformat(), end),
        event("after", end, after),
    ]}]
    assert [item["id"] for item in calendar.read(day)] == ["first", "last"]
    first, retry = calendar.calls
    assert first == retry
    assert datetime.fromisoformat(first["timeMin"]) <= lower
    assert datetime.fromisoformat(first["timeMax"]) >= upper


@pytest.mark.parametrize("local, source", [
    ("Pacific/Kiritimati", "Pacific/Honolulu"),
    ("Pacific/Honolulu", "Pacific/Kiritimati"),
])
def test_all_day_across_date_line(calendar, monkeypatch, local, source):
    def list_events(**params):
        lower = datetime.fromisoformat(params["timeMin"])
        upper = datetime.fromisoformat(params["timeMax"])
        items = []
        for offset in (-1, 0, 1):
            start = datetime(2026, 12, 12, tzinfo=ZoneInfo(source)) + timedelta(days=offset)
            end = start + timedelta(days=1)
            if start < upper and end > lower:
                items.append(dict(id=str(offset), start={"date": str(start.date())}, end={"date": str(end.date())}))
        return SimpleNamespace(execute=lambda: {"items": items})

    monkeypatch.setattr(calendar, "list", list_events)
    assert [item["id"] for item in calendar.read(zone=ZoneInfo(local))] == ["0"]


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


@pytest.mark.parametrize("scope", [
    "https://www.googleapis.com/auth/calendar",
    SCOPE + " https://www.googleapis.com/auth/calendar",
    "",
])
def test_conflicting_granted_scope_is_auth_before_any_api_call(calendar, scope):
    from _lib.connector import ConnectorError

    calendar.token_scope, calendar.pages = scope, [{"items": []}]
    with pytest.raises(ConnectorError) as error:
        calendar.read()
    assert error.value.code == "auth" and not calendar.calls


@pytest.mark.parametrize("scope", [None, SCOPE])
def test_omitted_or_matching_granted_scope_is_accepted(calendar, scope):
    calendar.token_scope, calendar.pages = scope, [{"items": [event("a")]}]
    assert [item["id"] for item in calendar.read()] == ["a"]


def test_rejects_broad_calendar_consent_before_read(calendar):
    from _lib.connector import ConnectorError

    calendar.secret["scopes"] = ["https://www.googleapis.com/auth/calendar"]
    with pytest.raises(ConnectorError) as error:
        calendar.read()
    assert error.value.code == "auth" and not calendar.calls


NOTE = "journey/2026/12/2026-12-12.md"
ARGS = ["--refresh", "--timezone", ROME.key, "--date", DAY.isoformat()]
CONFIG = "anatomy/integrations/google/work.md"


def test_refresh_discovery():
    plugins = SKILL.parents[2]
    marketplace = json.loads((plugins.parent / ".claude-plugin/marketplace.json").read_text())
    assert [p["source"] for p in marketplace["plugins"] if p["name"] == "connector-google"] == [
        "./plugins/connector-google"
    ]
    for plugin, skill in (("connector-google", SKILL.name), ("gilberto-core", "gilberto-capability-journey-agenda")):
        manifest = json.loads((plugins / plugin / ".claude-plugin/plugin.json").read_text())
        assert manifest["name"] == plugin and f"./skills/{skill}" in manifest["skills"]
        assert (plugins / plugin / "skills" / skill / "SKILL.md").is_file()


@pytest.fixture
def vault(tmp_path, monkeypatch, calendar):
    root = tmp_path.resolve()
    monkeypatch.setenv("GILBERTO_ROOT", str(root))
    monkeypatch.setenv("GILBERTO_UNATTENDED", "1")
    monkeypatch.delenv("GILBERTO_CORE_SKILLS", raising=False)
    files = {
        "anatomy/plugins.md": "| connector-google | 1 | today | yes | |\n",
        "anatomy/preferences.md": "## Integrations\n- google: work\n",
        CONFIG: f'---\nprovider: google\nprofile: work\nchannels: ["{CALENDAR}"]\nsecret: keychain:gilberto/google/work\n---\n',
        "anatomy/playbooks/journey/sources/google/_state.json": '{"url":{"fetched":["old"]}}',
        "anatomy/templates/journey/day/day.md": "---\ntype: journey-day\ntopics: []\n---\n\n# My day\n",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (root / "journey").mkdir()
    return root


def invoke(monkeypatch, capsys, *args, error=None):
    script = str(SKILL / "script.py")
    monkeypatch.setattr(sys, "argv", [script, *args])
    with pytest.raises(SystemExit) as exit:
        runpy.run_path(script, run_name="__main__")
    out, err = capsys.readouterr()
    assert PRIVATE not in out + err
    result = json.loads(out)
    assert exit.value.code == (1 if error else 0)
    if error:
        failure, = result["errors"]
        assert failure["code"] and failure["reason"].strip()
        if error is not True:
            assert failure["code"] == error
    else:
        assert not result["errors"]
    return result


def test_refresh_rerun_and_empty_snapshot(vault, calendar, monkeypatch, capsys):
    note = vault / NOTE
    page = {"items": [event("one")]}
    calendar.pages = [page, page, {"items": []}]
    first = invoke(monkeypatch, capsys, *ARGS)
    assert first["status"] == "ok" and first["written"] == [NOTE]
    assert note.read_text().count("Review") == 1 and "09:00" in note.read_text()
    before = note.read_bytes()
    os.utime(note, (1, 1))
    again = invoke(monkeypatch, capsys, *ARGS)
    assert again["status"] == "skipped" and again["skipped"] == [NOTE]
    assert note.read_bytes() == before and note.stat().st_mtime == 1
    invoke(monkeypatch, capsys, *ARGS)
    assert "Review" not in note.read_text() and "# My day" in note.read_text()


@pytest.mark.parametrize("explicit", [True, False])
def test_profile_precedence(vault, calendar, monkeypatch, capsys, explicit):
    folder = vault / "projects/Team"
    folder.mkdir(parents=True)
    (vault / "anatomy/preferences.md").write_text("## Integrations\n- google: home\n")
    (folder.parent / "projects.md").write_text("---\nconnectors: {google: other}\n---\n")
    slug = "other" if explicit else "work"
    (folder / "Team.md").write_text(f"---\nconnectors: {{google: {slug}}}\n---\n")
    calendar.pages = [{"items": [event("one")]}]
    args = ["--profile", "work"] if explicit else []
    invoke(monkeypatch, capsys, *ARGS, "--target", "projects/Team", *args)
    assert "Review" in (vault / NOTE).read_text()


def test_default_date_in_requested_zone(vault, calendar, monkeypatch, capsys):
    zone = ZoneInfo("Pacific/Kiritimati")
    calendar.pages = [{"items": []}]
    before = datetime.now(zone).date()
    invoke(monkeypatch, capsys, "--refresh", "--timezone", zone.key)
    assert datetime.fromisoformat(calendar.calls[0]["timeMin"]).date() in (before, datetime.now(zone).date())
    assert calendar.calls[0]["timeZone"] == zone.key


def snapshot(root):
    return {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("failure, code", [
    (RefreshError(PRIVATE), "auth"), (HttpError(404), "not-found"),
    (HttpError(429), "rate-limit"), (OSError(PRIVATE), "provider"),
])
def test_failed_second_page_preserves_vault(vault, calendar, monkeypatch, capsys, failure, code):
    calendar.pages = [{"items": [event("old")]}, {"items": [], "nextPageToken": "more"}] + [failure] * 3
    invoke(monkeypatch, capsys, *ARGS)
    before = snapshot(vault)
    invoke(monkeypatch, capsys, *ARGS, error=code)
    assert calendar.calls[-1]["pageToken"] == "more"
    assert snapshot(vault) == before


@pytest.mark.parametrize("path, old, new, args", [
    ("anatomy/plugins.md", "yes", "no", []),
    ("anatomy/preferences.md", "google: work", "", []),
    (CONFIG, "profile: work", "profile: home", []),
    (CONFIG, "provider: google", "provider: other", []),
    (CONFIG, "google/work", "google/home", []),
    (CONFIG, "keychain:gilberto/google/work", PRIVATE, []),
    (CONFIG, f'["{CALENDAR}"]', '["primary", "other"]', []),
    (CONFIG, "channels:", "unknown:", []),
    (CONFIG, "", "", ["--profile", "missing"]),
])
def test_unresolved_never_falls_back(vault, calendar, monkeypatch, capsys, path, old, new, args):
    note = vault / NOTE
    note.parent.mkdir(parents=True)
    note.write_text("# Manual\n")
    file = vault / path
    file.write_text(file.read_text().replace(old, new))
    calendar.pages = [{"items": [event("one")]}]
    before = snapshot(vault)
    invoke(monkeypatch, capsys, *ARGS, *args, error="profile-unresolved")
    assert not calendar.calls and snapshot(vault) == before


@pytest.mark.parametrize("args", [ARGS[1:], ["--ref", *ARGS[1:]], ["--refresh"], ["--refresh", "--timezone", PRIVATE]])
def test_requires_explicit_refresh_and_timezone(vault, calendar, monkeypatch, capsys, args):
    before = snapshot(vault)
    invoke(monkeypatch, capsys, *args, error=True)
    assert not calendar.calls and snapshot(vault) == before


def test_standalone_finds_sibling_core(vault):
    (vault / CONFIG).unlink()
    result = subprocess.run([sys.executable, "-I", str(SKILL / "script.py"), *ARGS], cwd=vault,
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=10)
    assert result.returncode == 1
    assert json.loads(result.stdout)["errors"][0]["code"] == "profile-unresolved"


def test_quota_exhaustion_preserves_agenda_without_reauthorization(vault, calendar, monkeypatch, capsys):
    calendar.pages = [{"items": [event("old")]}] + [HttpError(403, "quotaExceeded")] * 3
    invoke(monkeypatch, capsys, *ARGS)
    before = snapshot(vault)
    result = invoke(monkeypatch, capsys, *ARGS, error="rate-limit")
    reason = result["errors"][0]["reason"].lower()
    assert "quota" in reason and "wait" in reason and "reauthorize" not in reason
    assert snapshot(vault) == before


def test_requested_day_and_chronological_snapshot(calendar):
    from _lib import frontmatter

    day = date(2025, 12, 12)
    calendar.pages = [{"items": [
        event("later", "2025-12-12T09:00:00Z", "2025-12-12T10:00:00Z"),
        {"id": "leave", "start": {"date": str(day)}, "end": {"date": "2025-12-13"}},
        event("overnight", "2025-12-11T22:30:00Z", "2025-12-11T23:15:00Z"),
    ]}]
    items = calendar.read(day)
    assert [item["id"] for item in items] == ["overnight", "leave", "later"]
    fm, title = frontmatter.parse(items[0]["markdown"])
    assert (fm["type"], fm["created"], fm["source"], title) == ("calendar-event", str(day), CALENDAR, "Review")
    assert fm["start"] == "2025-12-11T23:30:00+01:00"


def test_refresh_preserves_caldav_and_manual_rows(vault, calendar, monkeypatch, capsys):
    from _lib import frontmatter

    agenda = SKILL.parents[2] / "gilberto-core/skills/gilberto-capability-journey-agenda/script.py"
    reconcile = runpy.run_path(str(agenda))["reconcile"]
    fm = dict(type="calendar-event", created=str(DAY), source=CALENDAR, source_profile="caldav:work",
              start=str(DAY), end="2026-12-13", all_day=True)
    dav = [{"id": "one", "markdown": frontmatter.dump(fm, "Leave")}]
    reconcile(vault, DAY, CALENDAR, "caldav:work", dav)
    note = vault / NOTE
    before = note.read_bytes() + b"- Manual\n### Tasks\n- [ ] Call\n"
    note.write_bytes(before)
    events = [event("two", "2026-12-12T10:00:00Z", "2026-12-12T10:30:00Z"), event("one")]
    calendar.pages = [{"items": events}, {"items": events[::-1]}, {"items": []}]
    invoke(monkeypatch, capsys, *ARGS)
    text = note.read_text()
    assert text.index("09:00") < text.index("11:00") and "Leave" in text
    assert not reconcile(vault, DAY, CALENDAR, "caldav:work", dav)
    assert invoke(monkeypatch, capsys, *ARGS)["status"] == "skipped"
    invoke(monkeypatch, capsys, *ARGS)
    assert note.read_bytes() == before
