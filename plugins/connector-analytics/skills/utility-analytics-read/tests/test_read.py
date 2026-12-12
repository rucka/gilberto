import importlib.util
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

PROJECT = "https://eu.posthog.com/project/42"
URL = PROJECT + "/insights/123?date_from=2026-03-23&date_to=2026-03-29"
KEY = "synthetic-personal-key"
REPORT = {
    "id": 123, "short_id": "AbC123xy", "timezone": "Europe/Rome",
    "resolved_date_range": {"date_from": "2026-03-22T23:00:00Z", "date_to": "2026-03-29T21:59:59.999999Z"},
    "result": [{"label": "Sales", "aggregated_value": 0}],
    "hasMore": False,
}


@pytest.fixture
def reader(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("analytics", Path(__file__).parents[1] / "script.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    folder = tmp_path / "anatomy/integrations/analytics"
    folder.mkdir(parents=True)
    (folder / "work.md").write_text(
        f"---\nprovider: analytics\nprofile: work\naccounts: [{PROJECT}]\n"
        "secret: keychain:gilberto/analytics/work\n---\n"
    )
    calls, responses = [], []

    def get(provider, profile):
        assert (provider, profile) == ("analytics", "work")
        return KEY

    class Connection:
        def __init__(self, host, timeout):
            assert host == "eu.posthog.com" and 0 < timeout <= 30

        def request(self, method, path, headers):
            calls.append((method, path))
            assert headers["Authorization"] == f"Bearer {KEY}"

        def getresponse(self):
            self.data = responses.pop(0)
            if isinstance(self.data, Exception):
                raise self.data
            self.status = self.data if isinstance(self.data, int) else 200
            return self

        def read(self, *args):
            return self.data if isinstance(self.data, bytes) else json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr(mod.secrets, "get", get)
    monkeypatch.setattr("http.client.HTTPSConnection", Connection)
    return mod, calls, responses


def test_project_week_spanning_dst(reader, tmp_path):
    mod, calls, responses = reader
    responses.append(REPORT)
    assert mod.read_insight(tmp_path, URL, "work") == REPORT
    (method, path), = calls
    assert method == "GET" and urlsplit(path).path == "/api/projects/42/insights/123/"
    query = parse_qs(urlsplit(path).query)
    assert query["refresh"] == ["force_blocking"]
    assert json.loads(query["filters_override"][0]) == {"date_from": "2026-03-23", "date_to": "2026-03-29"}


@pytest.mark.parametrize("url", [
    URL.replace("https:", "http:"), URL.replace("eu.", "us."), URL.replace("eu.", "evil@eu."),
    URL.replace(".com", ".com.evil"), URL.replace("42", "41"), URL.replace("123", "abc"),
    URL.replace("03-23", "03-30"), URL.replace("03-23", "02-30"), URL.replace("03-23", "03-22"),
    URL.replace("03-29", "3-29"), URL + "&date_to=2026-03-29", URL + "#fragment",
])
def test_bad_sources_never_connect(reader, tmp_path, url):
    mod, calls, _ = reader
    with pytest.raises(mod.ConnectorError):
        mod.read_insight(tmp_path, url, "work")
    assert not calls


def test_missing_profile_or_key(reader, tmp_path, monkeypatch):
    mod, calls, _ = reader
    for profile in ("missing", "../work", ""):
        with pytest.raises(mod.ConnectorError):
            mod.read_insight(tmp_path, URL, profile)
    monkeypatch.setattr(mod.secrets, "get", lambda *_: "")
    with pytest.raises(mod.ConnectorError) as error:
        mod.read_insight(tmp_path, URL, "work")
    assert error.value.code == "auth"
    assert not calls


@pytest.mark.parametrize("reply,code,attempts", [
    (401, "auth", 1), (403, "auth", 1), (404, "not-found", 1), (302, "provider", 1),
    (429, "rate-limit", 3), (503, "provider", 3), (TimeoutError(KEY), "provider", 3),
    (b"bad json", "provider", 1), ([], "provider", 1),
])
def test_redacted_failures(reader, tmp_path, reply, code, attempts):
    mod, calls, responses = reader
    responses.extend([reply] * attempts)
    with pytest.raises(mod.ConnectorError) as error:
        mod.read_insight(tmp_path, URL, "work")
    assert error.value.as_dict() == {"code": code}
    assert len(calls) == attempts


def test_transient_recovery(reader, tmp_path):
    mod, calls, responses = reader
    responses.extend([429, 502, REPORT])
    assert mod.read_insight(tmp_path, URL, "work") == REPORT
    assert calls == [calls[0]] * 3


@pytest.mark.parametrize("change", [
    {"id": 124}, {"deleted": True}, {"hasMore": True}, {"timezone": "UTC"}, {"timezone": "Invalid"},
    {"resolved_date_range": None}, {"query_status": {"complete": False}},
    {"resolved_date_range": {**REPORT["resolved_date_range"], "date_to": "2026-03-29T12:00:00Z"}},
    {"resolved_date_range": {**REPORT["resolved_date_range"], "date_from": "2026-03-23T00:00:00"}},
])
def test_reject_incomplete_or_stale(reader, tmp_path, change):
    mod, _, responses = reader
    responses.append({**REPORT, **change})
    with pytest.raises(mod.ConnectorError) as error:
        mod.read_insight(tmp_path, URL, "work")
    assert error.value.code == "provider"
