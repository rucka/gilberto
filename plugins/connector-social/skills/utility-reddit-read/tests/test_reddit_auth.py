import base64
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "gilberto-core/skills"))
import reddit_auth
import reddit_http
from _lib import secrets
from _lib.connector import ConnectorError

PROFILE = (
    "---\nprovider: reddit\nprofile: work\nsecret: keychain:gilberto/reddit/work\n"
    "accounts: [research_user]\nscopes: [read]\n---\n"
)
SECRET = "synthetic-client-id:synthetic-client-secret"


@pytest.fixture
def root(tmp_path, monkeypatch):
    d = tmp_path / "anatomy/integrations/reddit"
    d.mkdir(parents=True)
    (d / "work.md").write_text(PROFILE)
    monkeypatch.setattr(secrets, "get", lambda provider, profile: SECRET)
    monkeypatch.setattr(reddit_http, "_sleep", lambda s: None)
    return str(tmp_path)


def code(root, profile="work"):
    with pytest.raises(ConnectorError) as err:
        reddit_auth.get_token(root, profile)
    assert "synthetic" not in repr(err.value.as_dict()) + str(err.value)
    return err.value.code


def test_success_posts_client_credentials_and_returns_token_and_agent(root, https):
    fake = https((200, {"access_token": "synthetic-token", "token_type": "bearer"}))
    token, agent = reddit_auth.get_token(root, "work")
    assert token == "synthetic-token" and "u/research_user" in agent and "synthetic" not in agent
    (method, path, body, headers), = fake.requests
    assert fake.hosts == ["www.reddit.com"] and (method, path) == ("POST", "/api/v1/access_token")
    assert body == "grant_type=client_credentials"
    assert headers["Authorization"] == "Basic " + base64.b64encode(SECRET.encode()).decode()
    assert headers["User-Agent"] == agent


@pytest.mark.parametrize("profile", [None, "", "other", "Bad Profile"])
def test_unresolved_profile(root, profile):
    assert code(root, profile) == "profile-unresolved"


def test_missing_secret_is_unresolved(root, monkeypatch):
    def missing(provider, profile):
        raise ConnectorError("not-found")

    monkeypatch.setattr(secrets, "get", missing)
    assert code(root) == "profile-unresolved"


@pytest.mark.parametrize("secret", ["", "no-colon", ":secret", "id:", "id:sec ret"])
def test_malformed_secret_is_auth(root, monkeypatch, secret):
    monkeypatch.setattr(secrets, "get", lambda provider, profile: secret)
    assert code(root) == "auth"


@pytest.mark.parametrize("text", [
    PROFILE.replace("provider: reddit", "provider: other"),
    PROFILE.replace("keychain:gilberto/reddit/work", "keychain:gilberto/reddit/home"),
    PROFILE.replace("[research_user]", "[a, b]"),
    PROFILE.replace("[research_user]", "[bad user]"),
    PROFILE.replace("[research_user]", "[]"),
])
def test_invalid_profile_is_auth(root, text):
    (Path(root) / "anatomy/integrations/reddit/work.md").write_text(text)
    assert code(root) == "auth"


@pytest.mark.parametrize("reply,expected", [
    ((401, {}), "auth"), ((403, {}), "auth"),
    ((200, {"error": "invalid_grant"}), "auth"),
    ((200, {"access_token": ""}), "auth"),
    ((200, {"access_token": "has space"}), "auth"),
    ((200, b"not json"), "provider"),
    ((200, ["x"]), "provider"),
    ((302, {}), "provider"),
])
def test_rejected_or_malformed_token_response(root, https, reply, expected):
    https(reply)
    assert code(root) == expected


def test_rate_limit_retries_then_recovers(root, https):
    fake = https((429, {}), (429, {}), (200, {"access_token": "synthetic-token"}))
    assert reddit_auth.get_token(root, "work")[0] == "synthetic-token" and len(fake.requests) == 3


def test_rate_limit_exhausted(root, https):
    fake = https((429, {}), (429, {}), (429, {}))
    assert code(root) == "rate-limit" and len(fake.requests) == 3


@pytest.mark.parametrize("failure", [(503, {}), TimeoutError("synthetic-timeout")])
def test_transient_failures_are_bounded(root, https, failure):
    fake = https(failure, failure, failure)
    assert code(root) == "provider" and len(fake.requests) == 3


def test_token_never_leaves_function_on_echo(root, https):
    https((200, {"access_token": "synthetic-token", "echo": SECRET}))
    token, agent = reddit_auth.get_token(root, "work")
    assert token == "synthetic-token"
