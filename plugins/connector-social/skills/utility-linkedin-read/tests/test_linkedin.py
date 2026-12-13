import http.client
import json
import runpy
import socket
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import connector, frontmatter, integrations, secrets

BASE = "https://www.linkedin.com/feed/update/"
URN = "urn:li:share:123"
URL = BASE + URN
PAGE = "urn:li:organization:456"
TOKEN = "synthetic-private-token"
CONFIG = {
    "provider": "linkedin", "profile": "work", "accounts": [PAGE],
    "scopes": ["r_organization_social"], "secret": "keychain:gilberto/linkedin/work",
}


@pytest.fixture
def profile(tmp_path):
    path = tmp_path / "anatomy/integrations/linkedin/work.md"
    path.parent.mkdir(parents=True)
    path.write_text(frontmatter.dump(CONFIG, ""))
    return path


def test_page_configuration_passes_core_validation(profile):
    assert integrations.validate_integration(profile) == CONFIG


@pytest.fixture
def local(profile, tmp_path, monkeypatch):
    lookups = []

    def get(provider, name):
        lookups.append((provider, name))
        raise connector.ConnectorError("not-found")

    def no_network(*args, **kwargs):
        pytest.fail("unexpected network access during local validation")

    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(secrets, "get", get)

    def authorize(url=URL, name="work", error=None):
        check = runpy.run_path(str(SCRIPT))["_authorize"]
        if not error:
            return check(str(tmp_path), url, name)
        with pytest.raises(connector.ConnectorError) as failure:
            check(str(tmp_path), url, name)
        assert failure.value.code == error and failure.value.extra["reason"].strip()
        return lookups

    return authorize


@pytest.mark.parametrize("urn,suffix", [("urn:li:share:123", ""), ("urn:li:ugcPost:789", "/")])
def test_selects_post_and_organization(local, monkeypatch, urn, suffix):
    def get(provider, name):
        assert (provider, name) == ("linkedin", "work")
        return TOKEN

    monkeypatch.setattr(secrets, "get", get)
    assert local(BASE + urn + suffix) == (urn, PAGE, TOKEN)


@pytest.mark.parametrize("url", [
    URL.replace("https:", "http:"), URL.replace(".com", ".com.example"),
    URL.replace("www.", "user@www."), URL.replace("feed/update", "posts"),
    URL.replace("share", "activity"), URL.replace("123", "12a"),
    URL + "/urn:li:ugcPost:456", URL + "?id=urn:li:share:456", URL + "#urn:li:share:456",
    URL + "?token=private", URL + "\n",
])
def test_invalid_link_stops_before_credentials(local, url):
    assert local(url, error="provider") == []


@pytest.mark.parametrize("name", ["home", "../linkedin/work", ""])
def test_unknown_profile_never_falls_back(local, name):
    assert local(name=name, error="profile-unresolved") == []


@pytest.mark.parametrize("changes", [
    {"provider": "other"}, {"profile": "home"}, {"accounts": []},
    {"accounts": ["urn:li:person:123"]}, {"accounts": [PAGE, "urn:li:organization:789"]},
    {"scopes": []}, {"scopes": ["w_organization_social"]},
    {"secret": "keychain:gilberto/linkedin/home"}, {"secret": "keychain:gilberto/slack/work"},
])
def test_unapproved_profile_stops_before_credentials(local, profile, changes):
    profile.write_text(frontmatter.dump({**CONFIG, **changes}, ""))
    assert local(error="auth") == []


def test_missing_token_stops_after_selected_profile(local):
    assert local(error="auth") == [("linkedin", "work")]


def test_missing_secret_reference_stops_before_credentials(local, profile):
    profile.write_text(frontmatter.dump({k: v for k, v in CONFIG.items() if k != "secret"}, ""))
    assert local(error="auth") == []


def test_empty_token_is_not_authorized(local, monkeypatch):
    monkeypatch.setattr(secrets, "get", lambda provider, name: "")
    local(error="auth")


PRIVATE = "synthetic-private-commentary"
POST = {"id": URN, "author": PAGE, "lifecycleState": "PUBLISHED", "commentary": PRIVATE}


@pytest.fixture
def confirm(monkeypatch, capsys):
    replies, requests, delays = [], [], []
    retry = connector.retry
    monkeypatch.setattr(connector, "retry", lambda fn: retry(fn, sleep=delays.append))

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.linkedin.com" and 0 < timeout < 120

        def request(self, method, url, body=None, headers=None):
            assert method == "GET" and body is None
            assert headers["Authorization"] == f"Bearer {TOKEN}"
            assert headers["LinkedIn-Version"] == "202611"
            assert headers["X-Restli-Protocol-Version"] == "2.0.0"
            requests.append(url)

        def getresponse(self):
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            self.status, self.data = reply
            return self

        def getheader(self, name, default=None):
            return "https://example.org/" if name.lower() == "location" else default

        def read(self):
            return self.data if isinstance(self.data, bytes) else json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def invoke(*responses, urn=URN, error=None):
        replies.extend(responses)
        check = runpy.run_path(str(SCRIPT))["_confirm_publication"]
        if error:
            with pytest.raises(connector.ConnectorError) as failure:
                check(urn, PAGE, TOKEN)
            assert failure.value.code == error
            if error == "auth":
                assert failure.value.extra["reason"].strip()
            assert PRIVATE not in str(failure.value.as_dict())
            assert TOKEN not in str(failure.value.as_dict())
        else:
            assert check(urn, PAGE, TOKEN) is None
        out, err = capsys.readouterr()
        assert PRIVATE not in out + err and TOKEN not in out + err
        assert requests == ["/rest/posts/" + urn.replace(":", "%3A")] * len(responses)
        assert not replies
        return delays

    return invoke


@pytest.mark.parametrize("urn", [URN, "urn:li:ugcPost:789"])
def test_confirms_published_page_post_and_discards_payload(confirm, urn):
    assert confirm((200, {**POST, "id": urn}), urn=urn) == []


@pytest.mark.parametrize("data", [
    {**POST, "id": "urn:li:ugcPost:123"}, {**POST, "author": "urn:li:person:456"},
    {**POST, "author": "urn:li:organization:789"}, {**POST, "lifecycleState": "DRAFT"},
    {"id": URN, "author": PAGE}, [], b"bad json", b"\xff",
])
def test_rejects_unconfirmed_publication(confirm, data):
    assert confirm((200, data), error="provider") == []


@pytest.mark.parametrize("status,error", [
    (401, "auth"), (403, "auth"), (404, "not-found"), (302, "provider"), (500, "provider"),
])
def test_failed_read_stops_after_one_request(confirm, status, error):
    assert confirm((status, POST), error=error) == []


@pytest.mark.parametrize("transient", [(429, POST), TimeoutError(TOKEN)])
def test_retries_transient_read(confirm, transient):
    assert confirm(transient, (200, POST)) == [0.5]


@pytest.mark.parametrize("transient,error", [((429, POST), "rate-limit"), (TimeoutError(TOKEN), "provider")])
def test_stops_after_three_attempts(confirm, transient, error):
    assert confirm(transient, transient, transient, error=error) == [0.5, 1.0]


@pytest.fixture
def run(profile, tmp_path, monkeypatch):
    monkeypatch.setattr(secrets, "get", lambda provider, name: TOKEN)

    def invoke(*argv, error=None):
        module = runpy.run_path(str(SCRIPT))
        env = {"GILBERTO_ROOT": str(tmp_path)}
        monkeypatch.setitem(module["_run"].__globals__, "_confirm_publication", lambda *a: None)
        if error:
            with pytest.raises(connector.ConnectorError) as failure:
                module["_run"](list(argv), env)
            assert failure.value.code == error
            return None
        return module["_run"](list(argv), env)

    return invoke


def test_returns_one_link_only_item(run):
    [item] = run("--url", URL, "--profile", "work")
    fm, body = frontmatter.parse(item["markdown"])
    assert item["id"] == f"linkedin:work:{URN}"
    assert (fm["type"], fm["source"], fm["source_profile"]) == (connector.TYPE, URL, "linkedin:work")
    assert f"<{URL}>" in body and "## Notes" in body
    assert PRIVATE not in item["markdown"] and TOKEN not in item["markdown"]


@pytest.mark.parametrize("argv,error", [
    (["--profile", "work"], "provider"), (["--url", URL, "--bogus"], "provider"),
    (["--url", "https://example.org/x", "--profile", "work"], "provider"),
    (["--url", URL], "profile-unresolved"),
])
def test_rejects_bad_invocation(run, argv, error):
    run(*argv, error=error)
