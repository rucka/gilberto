import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "gilberto-core/skills"))
import reddit_api
import reddit_http
from _lib.connector import ConnectorError

AGENT = "gilberto:work:v1 (by /u/research_user)"


def listing(*children):
    return {"kind": "Listing", "data": {"children": [{"kind": "t3", "data": c} for c in children]}}


THREAD = {"id": "1abc2d", "subreddit": "Python", "removed_by_category": None, "title": "synthetic-title", "author": "synthetic-author"}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(reddit_http, "_sleep", lambda s: None)


def confirm(community="python", thread="1abc2d"):
    return reddit_api.confirm_thread("synthetic-token", AGENT, community, thread)


def code(**kw):
    with pytest.raises(ConnectorError) as err:
        confirm(**kw)
    assert "synthetic" not in repr(err.value.as_dict()) + str(err.value)
    return err.value.code


def test_match_returns_only_id_and_community(https):
    fake = https((200, listing(THREAD)))
    assert confirm() == ("1abc2d", "python")
    (method, path, body, headers), = fake.requests
    assert fake.hosts == ["oauth.reddit.com"] and method == "GET" and body is None
    assert path == "/api/info?id=t3_1abc2d&raw_json=1"
    assert headers == {"Authorization": "Bearer synthetic-token", "User-Agent": AGENT}


def test_short_link_takes_community_from_lookup(https):
    https((200, listing(THREAD)))
    assert confirm(community=None) == ("1abc2d", "python")


@pytest.mark.parametrize("reply,expected", [
    ((200, listing()), "not-found"),
    ((200, listing({**THREAD, "removed_by_category": "moderator"})), "not-found"),
    ((200, listing({**THREAD, "removed_by_category": "deleted"})), "not-found"),
    ((404, {}), "not-found"),
    ((403, {}), "not-found"),
    ((401, {}), "auth"),
    ((200, listing({**THREAD, "id": "zzzzzz"})), "provider"),
    ((200, listing({**THREAD, "subreddit": "other"})), "provider"),
    ((200, listing({**THREAD, "subreddit": None})), "provider"),
    ((200, listing(THREAD, THREAD)), "provider"),
    ((200, {"data": {"children": "x"}}), "provider"),
    ((200, {"data": ["x"]}), "provider"),
    ((200, {"data": {"children": [{"kind": "t1", "data": THREAD}]}}), "provider"),
    ((200, {"data": {"children": [["x"]]}}), "provider"),
    ((200, ["x"]), "provider"),
    ((200, b"<html>"), "provider"),
    ((301, {}), "provider"),
    ((302, {}), "provider"),
    ((400, {}), "provider"),
])
def test_typed_failures(https, reply, expected):
    fake = https(reply)
    assert code() == expected and len(fake.requests) == 1


def test_429_recovers_after_retries(https):
    fake = https((429, {}), (503, {}), (200, listing(THREAD)))
    assert confirm() == ("1abc2d", "python") and len(fake.requests) == 3


def test_429_exhausted(https):
    fake = https((429, {}), (429, {}), (429, {}))
    assert code() == "rate-limit" and len(fake.requests) == 3


@pytest.mark.parametrize("failure", [(500, {}), (503, {}), TimeoutError("synthetic-timeout"), ConnectionResetError("synthetic")])
def test_server_and_network_failures_exhaust_to_provider(https, failure):
    fake = https(failure, failure, failure)
    assert code() == "provider" and len(fake.requests) == 3


def test_oversized_response_rejected(https):
    https((200, b"x" * (reddit_http.MAX_BYTES + 10)))
    assert code() == "provider"
