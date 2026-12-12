import http.client
import json
import runpy
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL.parents[2] / "gilberto-core/skills"))
from _lib import connector, frontmatter, secrets

HOST = "news.api-us1.com"
KEY = "synthetic-private-key"
REF = "keychain:gilberto/email-marketing/work"
CONFIG = {"provider": "email-marketing", "profile": "work", "accounts": ["news"], "secret": REF}
SOURCE = "activecampaign:123"
PATH = "/api/3/campaigns/123"
REPORT = PATH + "/reportTotals"
CAMPAIGN = {"id": "123", "status": "5", "name": "Issue 3", "sdate": "2026-09-10T09:00:00+02:00"}
METADATA = {"campaign": CAMPAIGN}
TOTALS = {"status": 5, "sendAmt": 10, "uniqueOpens": 5, "subscriberClicks": 2, "unsubscribes": 0, "totalBounces": 1}


@pytest.fixture
def api(tmp_path, monkeypatch, capsys):
    profile = tmp_path / "anatomy/integrations/email-marketing/work.md"
    profile.parent.mkdir(parents=True)
    calls, lookups, replies, delays = [], [], [], []

    class Connection:
        def __init__(self, host, timeout):
            assert host == HOST and 0 < timeout < 120

        def request(self, method, path, headers):
            calls.append(path)
            assert method == "GET" and headers["Api-Token"] == KEY

        def getresponse(self):
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            self.status = reply if isinstance(reply, int) else 200
            self.body = b"private response" if self.status != 200 else json.dumps(reply).encode()
            return self

        def getheader(self, name, default=None):
            return "https://other.example/" if name.lower() == "location" else default

        def read(self):
            return self.body

        def close(self):
            pass

    retry = connector.retry
    monkeypatch.setattr(connector, "retry", lambda fn, **kw: retry(fn, **kw, sleep=delays.append))
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def read(*responses, source=SOURCE, config=CONFIG, url=f"https://{HOST}", key=KEY, error=None):
        def get(provider, name):
            lookups.append((provider, name))
            if key is None:
                raise connector.ConnectorError("not-found")
            return json.dumps({"url": url, "key": key})

        monkeypatch.setattr(secrets, "get", get)
        profile.write_text(frontmatter.dump(config, ""))
        replies.extend(responses)
        read_campaign = runpy.run_path(str(SKILL / "script.py"))["read_campaign"]
        if error:
            with pytest.raises(connector.ConnectorError) as failure:
                read_campaign(str(tmp_path), source, "work")
            assert failure.value.code == error
            output = str(failure.value.as_dict())
        else:
            assert read_campaign(str(tmp_path), source, "work") == ("news", CAMPAIGN, TOTALS)
            output = ""
        out, err = capsys.readouterr()
        for private in (KEY, "private response"):
            assert private not in output + out + err
        assert not replies

    return read, calls, lookups, delays


def test_authenticated_gets_in_order(api):
    read, calls, lookups, _ = api
    read(METADATA, TOTALS)
    assert lookups == [("email-marketing", "work")]
    assert calls == [PATH, REPORT]


@pytest.mark.parametrize("source", ["other:123", "activecampaign:", "activecampaign:0", "activecampaign:123/contacts"])
def test_invalid_source_before_access(api, source):
    read, calls, lookups, _ = api
    read(source=source, error="provider")
    assert not calls and not lookups


@pytest.mark.parametrize("change", [
    {"provider": "slack"}, {"profile": "home"}, {"secret": "keychain:gilberto/email-marketing/home"},
    {"secret": "keychain:gilberto/slack/work"},
])
def test_mismatched_profile_before_secret_lookup(api, change):
    read, calls, lookups, _ = api
    read(config=CONFIG | change, error="provider")
    assert not calls and not lookups


@pytest.mark.parametrize("url", [
    f"http://{HOST}", f"https://{HOST}.example", f"https://{HOST}@other.example", "https://other.api-us1.com",
])
def test_wrong_endpoint_before_request(api, url):
    read, calls, _, _ = api
    read(url=url, error="auth")
    assert not calls


@pytest.mark.parametrize("key", [None, ""])
def test_missing_key_before_request(api, key):
    read, calls, _, _ = api
    read(key=key, error="auth")
    assert not calls


@pytest.mark.parametrize("response", [
    {"campaign": CAMPAIGN | {"status": "0"}}, {"campaign": CAMPAIGN | {"id": "124"}}, {}, [], 307,
])
def test_never_follows_redirects_or_reads_totals_for_invalid_campaign(api, response):
    read, calls, _, _ = api
    read(response, error="provider")
    assert calls == [PATH]


@pytest.mark.parametrize("char", ["\x00", "\x85", "\u2028", "\u2029", "\u202e", "\ud800"])
def test_unsafe_campaign_name_stops_before_totals(api, char):
    read, calls, _, _ = api
    read({"campaign": CAMPAIGN | {"name": f"Issue{char}7"}}, error="provider")
    assert calls == [PATH]


@pytest.mark.parametrize("status, code", [(401, "auth"), (403, "auth"), (404, "not-found"), (302, "provider")])
def test_report_failure_is_typed_and_redacted(api, status, code):
    read, calls, _, _ = api
    read(METADATA, status, error=code)
    assert calls == [PATH, REPORT]


def test_timeout_redacted(api):
    read, calls, _, _ = api
    read(TimeoutError(KEY), error="provider")
    assert calls == [PATH]


def test_report_recovers_without_repeating_metadata(api):
    read, calls, _, delays = api
    read(METADATA, 429, TOTALS)
    assert calls == [PATH, REPORT, REPORT]
    assert delays == [0.5]


def test_rate_limit_stops_after_shared_retry_budget(api):
    read, calls, _, delays = api
    read(429, 429, 429, error="rate-limit")
    assert calls == [PATH] * 3
    assert delays == [0.5, 1]
