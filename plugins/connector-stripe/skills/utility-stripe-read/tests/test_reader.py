import http.client
import json
import runpy
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import frontmatter, integrations, secrets
from _lib.connector import ConnectorError

KEY = "rk_test_synthetic"
PROFILE = {"provider": "stripe", "profile": "work", "secret": "keychain:gilberto/stripe/work"}
START = int(datetime.fromisoformat("2025-12-29T00:00:00Z").timestamp())
END = START + 7 * 86400
NOW = datetime.fromisoformat("2026-01-05T00:00:00Z")
ROW = {
    "object": "balance_transaction", "id": "txn_A", "net": 9700, "currency": "usd",
    "reporting_category": "charge", "created": START, "available_on": END + 86400,
}


def page(*rows, more=False):
    return 200, {"object": "list", "url": "/v1/balance_transactions", "data": rows, "has_more": more}


@pytest.fixture
def profile(tmp_path):
    path = tmp_path / "anatomy/integrations/stripe/work.md"
    path.parent.mkdir(parents=True)
    path.write_text(frontmatter.dump(PROFILE, ""))
    return path


def test_profile_uses_core_contract(profile):
    assert integrations.validate_integration(profile) == PROFILE


@pytest.fixture
def stripe(profile, tmp_path, monkeypatch, capsys):
    lookups, requests, delays = [], [], []
    replies = []

    def get(provider, name):
        lookups.append((provider, name))
        if not replies:
            raise ConnectorError("not-found")
        return KEY

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.stripe.com" and 0 < timeout < 120

        def request(self, method, url, body=None, headers=None):
            parts = urlsplit(url)
            assert method == "GET" and body is None and parts.path == "/v1/balance_transactions"
            assert not parts.netloc and not parts.fragment and KEY not in url
            assert headers["Authorization"] == f"Bearer {KEY}" and "Stripe-Account" not in headers
            requests.append(parse_qs(parts.query, keep_blank_values=True))

        def getresponse(self):
            reply = replies.pop(0)
            if isinstance(reply, OSError):
                raise reply
            self.status, self.data, *headers = reply
            self.headers = headers[0] if headers else {}
            return self

        def getheader(self, name, default=None):
            return self.headers.get(name, default)

        def read(self):
            return self.data if isinstance(self.data, bytes) else json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr(secrets, "get", get)
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(time, "sleep", delays.append)

    def read(*responses, name="work", now=NOW, error=None):
        replies.extend(responses)
        reader = runpy.run_path(str(SCRIPT))["read_week"]
        env = {"GILBERTO_ROOT": str(tmp_path), "GILBERTO_UNATTENDED": "1"}
        if error:
            with pytest.raises(ConnectorError) as raised:
                reader(env, name, now)
            failure = raised.value.as_dict()
            assert failure["code"] == error and failure["reason"]
            assert KEY not in str(failure)
        else:
            return reader(env, name, now)

    yield read, lookups, requests, delays
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("now", [NOW, datetime.fromisoformat("2026-01-12T00:59:59+01:00")])
def test_previous_complete_utc_week_across_pages_and_year(stripe, now):
    read, lookups, requests, _ = stripe
    sunday = dict(ROW, id="txn_B", created=END - 1)
    first = page(dict(ROW, id="txn_C", created=END), sunday, more=True)
    second = page(ROW, dict(ROW, id="txn_D", created=START - 1))
    start, end, rows = read(first, second, now=now)
    assert (start, end) == (START, END)
    assert sorted(row["id"] for row in rows) == ["txn_A", "txn_B"]
    assert lookups == [("stripe", "work")]
    initial, following = requests
    assert initial["created[gte]"] == [str(START)] and initial["created[lt]"] == [str(END)]
    assert set(initial) <= {"created[gte]", "created[lt]", "limit"}
    assert following == dict(initial, starting_after=["txn_B"])


@pytest.mark.parametrize("changes", [
    {"provider": "linear"}, {"profile": "other"}, {"secret": "keychain:gilberto/stripe/other"},
    {"secret": "keychain:gilberto/linear/work"}, {"secret": KEY},
])
def test_unbound_profile_never_resolves_key(profile, stripe, changes):
    read, lookups, requests, _ = stripe
    profile.write_text(frontmatter.dump({**PROFILE, **changes}, ""))
    read(page(), error="auth")
    assert not lookups and not requests


def test_missing_profile_or_key_never_switches_account(stripe):
    read, lookups, requests, _ = stripe
    read(name="other", error="profile-unresolved")
    read(error="auth")
    assert lookups == [("stripe", "work")] and not requests


@pytest.mark.parametrize("status, code", [(401, "auth"), (403, "auth"), (404, "not-found"), (302, "provider")])
def test_permanent_failure_no_retry_or_fallback(stripe, status, code):
    read, lookups, requests, delays = stripe
    read((status, {"error": KEY}), error=code)
    assert lookups == [("stripe", "work")] and len(requests) == 1 and not delays


@pytest.mark.parametrize("late", [
    (200, b"{"), (200, {"data": []}), (200, {"data": [], "has_more": "false"}),
    page(more=True), page(ROW, more=True), page(None), page({}),
    page(dict(ROW, id="")), page(dict(ROW, created=False)), page(dict(ROW, currency="usd\n")),
    page(dict(ROW, reporting_category=None)), page(dict(ROW, net=True)), page(dict(ROW, net=1.5)),
    page(dict(ROW, net="9700")),
])
def test_invalid_or_stalled_second_page_discards_first(stripe, late):
    read, _, requests, _ = stripe
    read(page(ROW, more=True), late, error="provider")
    assert len(requests) == 2


def test_rate_limit_retries_same_cursor_and_recovers(stripe):
    read, _, requests, delays = stripe
    _, _, rows = read(page(ROW, more=True), (429, {}, {"Retry-After": "2"}), page(dict(ROW, id="txn_B")))
    assert len(rows) == 2 and len(requests) == 3 and requests[1] == requests[2]
    assert len(delays) == 1 and 2 <= delays[0] < 120


@pytest.mark.parametrize("failure, code", [
    ((429, {"error": KEY}), "rate-limit"), ((503, {}), "provider"), (OSError(KEY), "provider"),
])
def test_exhausted_backoff_discards_all_pages(stripe, failure, code):
    read, _, requests, delays = stripe
    read(page(ROW, more=True), failure, failure, failure, error=code)
    assert len(requests) == 4 and requests[1] == requests[2] == requests[3]
    assert len(delays) == 2 and 0 < delays[0] < delays[1] and sum(delays) < 120


def test_retry_after_exceeding_fetch_deadline(stripe):
    read, _, requests, delays = stripe
    read((429, {}, {"Retry-After": "600"}), error="rate-limit")
    assert len(requests) == 1 and not delays


def test_all_pages_share_fetch_deadline(stripe, monkeypatch):
    read, _, requests, _ = stripe
    monkeypatch.setattr(time, "monotonic", lambda: 120 if requests else 0)
    read(page(ROW, more=True), error="provider")
    assert len(requests) == 1
