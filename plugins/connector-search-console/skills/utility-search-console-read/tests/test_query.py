import http.client
import json
import runpy
from functools import partial
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
SITE = "sc-domain:example.org"
WEEK = "2025-03-06|2025-03-12"
TOKEN = (200, {"access_token": "private-access", "scope": SCOPE, "token_type": "Bearer"})
DATA = (200, {"rows": [{"keys": ["2025-03-06"], "clicks": 2, "impressions": 17}]})
CONFIG = "---\nprovider: search-console\nprofile: work\nsecret: keychain:gilberto/search-console/work\n---\n"


@pytest.fixture
def api(tmp_path, monkeypatch, capsys):
    profile = tmp_path / "anatomy/integrations/search-console/work.md"
    profile.parent.mkdir(parents=True)
    profile.write_text(CONFIG)
    secret = dict(client_id="private-id", client_secret="private-secret", refresh_token="private-refresh", scopes=[SCOPE])
    requests, delays, replies, lookups = [], [], [], []

    def get_secret(provider, profile):
        lookups.append((provider, profile))
        return json.dumps(secret)

    class Connection:
        def __init__(self, host, timeout=None):
            self.host = host
            assert 0 < timeout < 120

        def request(self, method, url, body=None, headers=None):
            assert method == "POST"
            requests.append((self.host, url, body, {k.lower(): v for k, v in headers.items()}))

        def getresponse(self):
            response = replies.pop(0)
            if isinstance(response, Exception):
                raise response
            status, data = response
            stream = BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
            stream.status = status
            return stream

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    reader = runpy.run_path(str(Path(__file__).parents[1] / "script.py"))
    from _lib import connector, secrets

    monkeypatch.setattr(secrets, "get", get_secret)
    monkeypatch.setattr(connector, "retry", partial(connector.retry, sleep=delays.append))

    def run(*responses, site=SITE, error=None):
        replies.extend(responses)
        argv = [f"--url={site}|{WEEK}", "--profile=work"]
        env = {"GILBERTO_ROOT": str(tmp_path), "GILBERTO_UNATTENDED": "1"}
        status = connector.run_utility(reader["_run"], argv, env)
        out, err = capsys.readouterr()
        assert "private-" not in out + err
        assert not replies
        result = json.loads(out)
        if error:
            assert status == 1
            failure, = result["errors"]
            assert failure["code"] == error
            return failure
        assert status == 0
        return result["items"]

    return SimpleNamespace(run=run, requests=requests, delays=delays, profile=profile, secret=secret, lookups=lookups)


@pytest.mark.parametrize(("site", "encoded"), [
    (SITE, "sc-domain%3Aexample.org"),
    ("https://blog.example.org/news/", "https%3A%2F%2Fblog.example.org%2Fnews%2F"),
])
def test_refresh_then_query_web_property(api, site, encoded):
    item, = api.run(TOKEN, DATA, site=site)
    assert "Clicks: 2" in item["markdown"]
    from _lib import frontmatter

    assert frontmatter.parse(item["markdown"])[0]["source_profile"] == "search-console:work"
    assert api.lookups == [("search-console", "work")]
    (host, path, body, headers), (query_host, query_path, query, auth) = api.requests
    assert (host, path) == ("oauth2.googleapis.com", "/token")
    assert headers["content-type"].startswith("application/x-www-form-urlencoded")
    form = parse_qs(body.decode() if isinstance(body, bytes) else body)
    assert form.pop("scope", [SCOPE]) == [SCOPE]
    assert form == {"grant_type": ["refresh_token"], "client_id": ["private-id"],
                    "client_secret": ["private-secret"], "refresh_token": ["private-refresh"]}
    assert query_host == "www.googleapis.com"
    assert query_path == f"/webmasters/v3/sites/{encoded}/searchAnalytics/query"
    assert auth["authorization"] == "Bearer private-access"
    assert auth["content-type"].startswith("application/json")
    assert json.loads(query) == {
        "startDate": "2025-03-06", "endDate": "2025-03-12", "type": "web",
        "aggregationType": "byProperty", "dimensions": ["date"], "dataState": "all",
    }


@pytest.mark.parametrize("config", [
    CONFIG.replace("provider: search-console", "provider: google"),
    CONFIG.replace("profile: work", "profile: home"),
    CONFIG.replace("/work", "/home"),
])
def test_reject_mismatched_integration_before_secret_lookup(api, config):
    api.profile.write_text(config)
    api.run(error="profile-unresolved")
    assert not api.lookups and not api.requests


def test_invalid_property_never_reaches_google(api):
    api.run(site="example.org", error="provider")
    assert not api.requests


@pytest.mark.parametrize("field,value", [("scopes", [SCOPE, "extra"]), ("scopes", []), ("refresh_token", "")])
def test_reject_invalid_credentials_before_refresh(api, field, value):
    api.secret[field] = value
    api.run(error="auth")
    assert not api.requests


@pytest.mark.parametrize("response", [
    (400, {"error": "invalid_grant", "error_description": "private-expired"}),
    (200, {"access_token": "private-access", "scope": "other"}),
    (200, {"error": "private-missing-token"}),
])
def test_failed_refresh_never_queries(api, response):
    api.run(response, error="auth")
    assert len(api.requests) == 1


def test_refresh_never_follows_redirects(api):
    api.run((307, {}), error="provider")
    assert len(api.requests) == 1


def test_denial_names_property_and_never_switches_account(api):
    failure = api.run(TOKEN, (403, {"error": {"message": "private-denied"}}), error="auth")
    assert SITE in str(failure) and "permission" in str(failure).lower()
    assert api.lookups == [("search-console", "work")]
    assert len(api.requests) == 2 and not api.delays


@pytest.mark.parametrize("status,code", [(401, "auth"), (404, "not-found"), (302, "provider"), (200, "provider")])
def test_redacted_failure_without_retry_or_redirect(api, status, code):
    api.run(TOKEN, (status, b"private-invalid-json"), error=code)
    assert len(api.requests) == 2 and not api.delays


@pytest.mark.parametrize("failure,code", [
    ((403, {"error": {"errors": [{"reason": "quotaExceeded"}], "message": "private-quota"}}), "rate-limit"),
    ((429, {}), "rate-limit"),
    ((503, {}), "provider"),
    (TimeoutError("private-timeout"), "provider"),
])
def test_retry_limit_and_backoff(api, failure, code):
    api.run(TOKEN, failure, failure, failure, error=code)
    assert api.delays == [0.5, 1]
    assert api.requests[1] == api.requests[2] == api.requests[3]


def test_transient_refresh_and_query_failures_recover(api):
    item, = api.run((503, {}), TOKEN, (429, {}), DATA)
    assert "Impressions: 17" in item["markdown"]
    assert api.delays == [0.5, 0.5]
