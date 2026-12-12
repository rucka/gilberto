import http.client
import json
import runpy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
URL = "https://acme.slack.com/archives/C123ABCDE/p1700000000123456"
ROOT = "1700000000.123456"
TOKEN = "synthetic-private-token"
AUTH = {"ok": True, "url": "https://acme.slack.com/", "team_id": "T01234567"}


@pytest.fixture
def slack(monkeypatch, capsys):
    reader = runpy.run_path(str(SCRIPT))
    from _lib import connector, secrets

    calls, profiles, responses = [], [], [AUTH]

    def get(provider, profile):
        profiles.append((provider, profile))
        if profile == "missing":
            raise connector.ConnectorError("not-found")
        return TOKEN

    class Connection:
        def __init__(self, host, timeout):
            assert host == "slack.com" and 0 < timeout < 120

        def request(self, method, path, headers):
            assert method == "GET" and TOKEN not in path
            assert headers["Authorization"] == f"Bearer {TOKEN}"
            url = urlsplit(path)
            calls.append((url.path, parse_qs(url.query)))

        def getresponse(self):
            self.data = responses.pop(0)
            if isinstance(self.data, Exception):
                raise self.data
            return self

        status = 200

        def read(self):
            return json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr(secrets, "get", get)
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def invoke(url=URL, profile="work", error=None):
        argv = [f"--url={url}", f"--profile={profile}"]
        code = connector.run_utility(reader["_run"], argv, {})
        out, err = capsys.readouterr()
        assert TOKEN not in out + err
        result = json.loads(out)
        if error:
            assert code == 1 and set(result) == {"errors"}
            failure, = result["errors"]
            assert failure["code"] == error and failure["reason"]
        else:
            assert code == 0
            return result["items"]

    return reader, calls, profiles, responses, invoke


@pytest.mark.parametrize("link", [
    URL, URL.replace("00123456", "01999999") + f"?thread_ts={ROOT}&cid=C123ABCDE",
])
def test_authorizes_only_selected_workspace_and_resolves_root(slack, link):
    reader, calls, profiles, _, _ = slack
    assert reader["_authorize"](link, "work") == (TOKEN, "T01234567", "C123ABCDE", ROOT)
    assert profiles == [("slack", "work")]
    assert calls == [("/api/auth.test", {})]


@pytest.mark.parametrize("link", [
    URL.replace("https", "http"), URL.replace("acme.", ""), URL.replace(".com", ".com.evil"),
    URL.replace("acme", "user@acme"), URL.replace("/C", "/D"), URL.replace("/C", "/G"),
    URL[:-1], URL + "/more", URL + "?thread_ts=bad", URL + "?cid=CWRONG123",
    URL + f"?thread_ts={ROOT}&thread_ts={ROOT}", URL + "#fragment", URL + "?token=private",
])
def test_invalid_link_never_contacts_slack(slack, link):
    _, calls, profiles, _, invoke = slack
    invoke(link, error="provider")
    assert not calls and not profiles


@pytest.mark.parametrize("profile", ["missing", "work"])
def test_missing_secret_or_wrong_workspace_stops_before_read(slack, profile):
    _, calls, profiles, responses, invoke = slack
    responses[0] = dict(AUTH, url="https://elsewhere.slack.com/")
    invoke(profile=profile, error="auth")
    assert profiles == [("slack", profile)]
    assert calls == ([] if profile == "missing" else [("/api/auth.test", {})])


def test_invalid_token_does_not_leak_provider_payload(slack):
    _, calls, _, responses, invoke = slack
    responses[0] = {"ok": False, "error": "invalid_auth", "detail": TOKEN}
    invoke(error="auth")
    assert calls == [("/api/auth.test", {})]
