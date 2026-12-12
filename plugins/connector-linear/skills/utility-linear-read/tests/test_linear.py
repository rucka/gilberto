import http.client
import json
import re
import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import connector, frontmatter, integrations, secrets

WORKSPACE = "00000000-0000-4000-8000-000000000001"
PROJECT = "00000000-0000-4000-8000-000000000002"
OTHER = "00000000-0000-4000-8000-000000000003"
URL = "https://linear.app/acme/project/status-abcdef012345"
TOKEN = "synthetic-private-key"
CONFIG = {
    "provider": "linear", "profile": "work", "secret": "keychain:gilberto/linear/work",
    "accounts": [f"workspace:{WORKSPACE}"], "channels": [f"project:{PROJECT}"],
}
ACCESS = {"organization": {"id": WORKSPACE}, "project": {"id": PROJECT, "url": URL}}


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("GILBERTO_ROOT", str(tmp_path))
    path = tmp_path / "anatomy/integrations/linear/work.md"
    path.parent.mkdir(parents=True)
    path.write_text(frontmatter.dump(CONFIG, ""))
    return path


def test_binding_passes_core_validation(profile):
    assert integrations.validate_integration(profile) == CONFIG


@pytest.fixture
def linear(profile, monkeypatch, capsys):
    lookups, requests, replies = [], [], []

    def get(provider, name):
        lookups.append((provider, name))
        if not replies:
            raise connector.ConnectorError("not-found")
        return TOKEN

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.linear.app" and 0 < timeout < 120

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/graphql")
            assert headers["Authorization"] == TOKEN
            payload = json.loads(body)
            assert TOKEN not in str(payload)
            assert not re.search(r"\bmutation\b", payload["query"])
            requests.append(payload)

        def getresponse(self):
            self.status, self.data = replies.pop(0)
            return self

        def read(self):
            return json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr(secrets, "get", get)
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def invoke(error=None, url=URL, name="work"):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url={url}", f"--profile={name}"])
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        assert TOKEN not in out + err
        result = json.loads(out)
        if error:
            assert exit.value.code == 1 and set(result) == {"errors"}
            failure, = result["errors"]
            assert failure["code"] == error and failure["reason"]
        else:
            assert exit.value.code == 0
            return result["items"]

    return invoke, lookups, requests, replies


@pytest.mark.parametrize("changes", [
    {"provider": "other"}, {"profile": "home"}, {"accounts": []}, {"channels": []},
    {"accounts": ["workspace:Acme"]}, {"channels": ["project:Status"]},
    {"secret": "keychain:gilberto/linear/home"}, {"secret": "keychain:gilberto/slack/work"},
])
def test_unbound_profile_never_resolves_credentials(profile, linear, changes):
    invoke, lookups, requests, _ = linear
    profile.write_text(frontmatter.dump({**CONFIG, **changes}, ""))
    invoke("auth")
    assert not lookups and not requests


def test_missing_profile_cannot_fall_back_to_work(linear):
    invoke, lookups, requests, _ = linear
    invoke("profile-unresolved", name="home")
    assert not lookups and not requests


@pytest.mark.parametrize("url", [URL.replace("https", "http"), URL.replace(".app", ".app.example"), URL + "?key=x"])
def test_invalid_source_stops_before_keychain(linear, url):
    invoke, lookups, requests, _ = linear
    invoke("provider", url=url)
    assert not lookups and not requests


def test_missing_key_stops_before_graphql(linear):
    invoke, lookups, requests, _ = linear
    invoke("auth")
    assert lookups == [("linear", "work")] and not requests


@pytest.mark.parametrize("status, reply, error", [
    (401, {"message": TOKEN}, "auth"),
    (403, {"message": TOKEN}, "auth"),
    (200, {"errors": [{"message": TOKEN, "extensions": {"code": "FORBIDDEN"}}], "data": ACCESS}, "auth"),
    (200, {"data": dict(ACCESS, organization={"id": OTHER})}, "auth"),
    (200, {"data": dict(ACCESS, project={"id": OTHER, "url": URL})}, "auth"),
    (200, {"data": dict(ACCESS, project={"id": PROJECT, "url": URL.replace("acme", "other")})}, "auth"),
    (200, {"data": dict(ACCESS, project=None)}, "not-found"),
])
def test_access_failure_never_lists_issues_or_switches_accounts(linear, status, reply, error):
    invoke, lookups, requests, replies = linear
    replies.append((status, reply))
    invoke(error)
    assert lookups == [("linear", "work")]
    request, = requests
    assert "issues" not in request["query"]


def test_matching_profile_verifies_workspace_and_project_before_issues(linear):
    invoke, lookups, requests, replies = linear
    replies.append((200, {"data": ACCESS}))
    replies.append((200, {"data": {"project": {"id": PROJECT, "issues": {
        "nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None},
    }}}}))
    assert invoke() == []
    assert lookups == [("linear", "work")]
    query = requests[0]["query"]
    assert re.search(r"organization\s*{\s*id\b", query)
    assert re.search(r"project\s*\(\s*id:\s*\$\w+\s*\)\s*{\s*id\s+url\b", query)
    assert "String!" in query and PROJECT in requests[0]["variables"].values()
    assert "issues" not in query
