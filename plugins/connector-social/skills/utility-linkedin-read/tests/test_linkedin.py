import runpy
import socket
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import connector, frontmatter, integrations, secrets

BASE = "https://www.linkedin.com/feed/update/"
URL = BASE + "urn:li:share:123"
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
