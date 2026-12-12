import http.client
import json
import runpy
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
ID = "e6a77e3b-1135-4ebe-9f48-52b54d8c735a"
URL = "https://www.notion.so/acme/Plan-" + ID.replace("-", "")
TOKEN = "synthetic-private-token"
PAGE = {"object": "page", "id": ID, "properties": {}, "url": URL}


def block(n, kind="paragraph", children=False):
    return {
        "object": "block", "id": ID[:-1] + str(n), "type": kind, "has_children": children,
        kind: {"rich_text": [{"plain_text": f"Private point {n}"}]},
    }


def batch(*blocks, cursor=None):
    return {"object": "list", "results": list(blocks), "has_more": bool(cursor), "next_cursor": cursor}


@pytest.fixture
def notion(monkeypatch, capsys):
    calls, profiles, sleeps, replies = [], [], [], []

    def get(provider, profile):
        profiles.append((provider, profile))
        if profile == "missing":
            from _lib.connector import ConnectorError
            raise ConnectorError("not-found")
        return TOKEN

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.notion.com" and 0 < timeout < 120

        def request(self, method, path, headers):
            assert method == "GET" and TOKEN not in path
            assert headers["Authorization"] == f"Bearer {TOKEN}" and headers["Notion-Version"]
            url = urlsplit(path)
            calls.append((url.path.replace("-", ""), parse_qs(url.query).get("start_cursor")))

        def getresponse(self):
            self.data = replies.pop(0)
            if isinstance(self.data, Exception):
                raise self.data
            self.status = self.data if isinstance(self.data, int) else 200
            return self

        def getheader(self, name, default=None):
            return "3" if name == "Retry-After" else default

        def read(self):
            return json.dumps(self.data if self.status == 200 else {"message": TOKEN}).encode()

        def close(self):
            pass

    monkeypatch.setenv("GILBERTO_UNATTENDED", "1")
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(time, "sleep", sleeps.append)
    monkeypatch.setattr(time, "monotonic", lambda: sum(sleeps))

    def invoke(*responses, url=URL, profile="work", error=None):
        read = runpy.run_path(str(SCRIPT))["_read"]
        from _lib import connector, secrets

        monkeypatch.setattr(secrets, "get", get)
        replies.extend(responses)
        if not error:
            return read(url, profile)
        with pytest.raises(connector.ConnectorError) as failure:
            read(url, profile)
        assert failure.value.code == error and failure.value.extra["reason"]
        details = json.dumps(failure.value.as_dict())
        assert TOKEN not in details and "Private point" not in details

    yield invoke, calls, profiles, sleeps
    out, err = capsys.readouterr()
    assert TOKEN not in out + err and "Private point" not in out + err


@pytest.mark.parametrize("url", [
    URL.replace("https", "http"), URL.replace(".so", ".so.invalid"),
    URL.replace("www.", "user@www."), URL[:-1], URL + "/more", "not a URL",
])
def test_bad_link_precedes_credentials_and_network(notion, url):
    invoke, calls, profiles, _ = notion
    invoke(url=url, error="provider")
    assert not calls and not profiles


def test_missing_secret_never_switches_profiles(notion):
    invoke, calls, profiles, _ = notion
    invoke(profile="missing", error="auth")
    assert profiles == [("notion", "missing")] and not calls


def test_unattended_get_follows_children_and_retries_same_cursor(notion):
    invoke, calls, profiles, sleeps = notion
    parent = block(1, "toggle", True)
    page, blocks = invoke(
        PAGE, batch(parent, block(2, "child_page", True), block(3, "file"), block(4, "link_to_page")),
        batch(block(5), cursor="next+/="), 429, batch(block(6)),
    )
    assert page["id"] == ID
    assert [b["id"] for b in blocks] == [parent["id"], block(5)["id"], block(6)["id"]]
    assert profiles == [("notion", "work")] and sleeps == [3]
    root, child = ID.replace("-", ""), parent["id"].replace("-", "")
    assert calls == [
        (f"/v1/pages/{root}", None), (f"/v1/blocks/{root}/children", None),
        (f"/v1/blocks/{child}/children", None),
        (f"/v1/blocks/{child}/children", ["next+/="]),
        (f"/v1/blocks/{child}/children", ["next+/="]),
    ]


@pytest.mark.parametrize("status, code", [(401, "auth"), (403, "auth"), (404, "not-found"), (500, "provider")])
def test_redacted_failure_for_selected_profile(notion, status, code):
    invoke, calls, profiles, _ = notion
    invoke(status, error=code)
    assert profiles == [("notion", "work")] and len(calls) == 1


def test_exhausted_throttle_stays_inside_fetch_timeout(notion):
    invoke, calls, _, sleeps = notion
    invoke(*([429] * 41), error="rate-limit")
    assert 0 < sum(sleeps) < 120 and len(calls) == len(sleeps) + 1


@pytest.mark.parametrize("last", [
    TimeoutError(TOKEN), {}, dict(batch(block(2)), has_more=True), batch(block(2), cursor="again"),
])
def test_incomplete_pagination_discards_partial_page(notion, last):
    invoke, calls, _, _ = notion
    invoke(PAGE, batch(block(1), cursor="again"), last, error="provider")
    assert len(calls) == 3
