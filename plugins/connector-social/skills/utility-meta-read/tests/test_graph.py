import http.client
import json
import runpy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
PAGE = "123456789"
TOKEN = "synthetic-page-token"
NEXT = f"https://elsewhere.invalid/posts?access_token={TOKEN}"
CURSOR = "next+/=&page=other"
POSTS = f"/v27.0/{PAGE}/published_posts"
ME = ("/v27.0/me", {"fields": ["id"]})
FIRST = {"data": [{"id": f"{PAGE}_1"}], "paging": {"next": NEXT, "cursors": {"after": CURSOR}}}


def failure(code):
    return {"error": {"code": code, "message": f"private {TOKEN} {NEXT}"}}


@pytest.fixture
def graph(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(SCRIPT.parents[3] / "gilberto-core/skills"))
    from _lib import connector, secrets

    calls, profiles, delays = [], [], []
    responses = [(200, {"id": PAGE})]

    def get(provider, profile):
        profiles.append((provider, profile))
        if profile == "missing":
            raise connector.ConnectorError("not-found")
        return TOKEN

    class Connection:
        def __init__(self, host, timeout):
            assert host == "graph.facebook.com" and 0 < timeout < 120

        def request(self, method, path, headers):
            assert method == "GET" and headers["Authorization"] == f"Bearer {TOKEN}"
            url = urlsplit(path)
            assert not url.netloc and url.path in (ME[0], POSTS)
            query = parse_qs(url.query, keep_blank_values=True)
            assert TOKEN not in path and "access_token" not in query
            calls.append((url.path, query))

        def getresponse(self):
            self.status, self.body = responses.pop(0)
            return self

        def read(self):
            if isinstance(self.body, Exception):
                raise self.body
            return json.dumps(self.body).encode()

        def close(self):
            pass

    retry = connector.retry
    monkeypatch.setattr(connector, "retry", lambda fn: retry(fn, sleep=delays.append))
    monkeypatch.setattr(secrets, "get", get)
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def read(page=PAGE, profile="editorial", error=None):
        assert SCRIPT.is_file(), "missing utility-meta-read/script.py"
        reader = runpy.run_path(str(SCRIPT))["_read"]
        argv = [f"--url={page}", f"--profile={profile}"]
        if error:
            assert connector.run_utility(reader, argv, {}) == 1
        else:
            posts = reader(argv, {})
        out, err = capsys.readouterr()
        assert TOKEN not in out + err and "elsewhere.invalid" not in out + err
        if not error:
            return posts
        result = json.loads(out)
        assert set(result) == {"errors"}
        problem, = result["errors"]
        assert problem["code"] == error and problem["reason"]
        if error == "auth":
            reason = problem["reason"].lower()
            assert "page" in reason and ("grant" in reason or "permission" in reason)
            assert "renew" in reason or "reauthoriz" in reason

    return read, calls, profiles, responses, delays


def test_selected_page_only_rebuilds_next_request_from_opaque_cursor(graph):
    read, calls, profiles, responses, _ = graph
    last = {"data": [{"id": f"{PAGE}_2"}], "paging": {"cursors": {"after": "end"}}}
    responses.extend([(200, FIRST), (200, last)])
    assert read() == FIRST["data"] + last["data"]
    assert profiles == [("meta", "editorial")]
    me, first, second = calls
    assert me == ME and first[0] == POSTS
    fields, = first[1]["fields"]
    assert set(fields.split(",")) == {"id", "message", "created_time", "permalink_url"}
    assert "after" not in first[1] and second == (POSTS, dict(first[1], after=[CURSOR]))


@pytest.mark.parametrize("page,profile", [
    ("me", "work"), ("１２３", "work"), ("123/other", "work"), ("123?fields=id", "work"),
    (PAGE, ""), (PAGE, "../default"), (PAGE, "meta:other"),
])
def test_invalid_input_never_reads_credentials_or_connects(graph, page, profile):
    read, calls, profiles, _, _ = graph
    read(page, profile, error="provider")
    assert not calls and not profiles


def test_missing_secret_never_falls_back_to_another_profile(graph):
    read, calls, profiles, _, _ = graph
    read(profile="missing", error="auth")
    assert profiles == [("meta", "missing")] and not calls


def test_other_page_token_cannot_read_posts(graph):
    read, calls, _, responses, _ = graph
    responses[0] = (200, {"id": "987654321"})
    read(error="auth")
    assert calls == [ME]


@pytest.mark.parametrize("code", [190, 200, 283])
def test_second_page_denial_returns_only_redacted_recovery_guidance(graph, code):
    read, calls, _, responses, delays = graph
    responses.extend([(200, FIRST), (400, failure(code))])
    read(error="auth")
    assert len(calls) == 3 and not delays


def test_repeated_cursor_rejected_before_another_request(graph):
    read, calls, _, responses, _ = graph
    responses.extend([(200, FIRST)] * 2)
    read(error="provider")
    assert len(calls) == 3


@pytest.mark.parametrize("status,code", [(429, 4), (400, 80001)])
def test_throttling_stops_after_bounded_backoff(graph, status, code):
    read, calls, _, responses, delays = graph
    responses.extend([(status, failure(code))] * 3)
    read(error="rate-limit")
    assert delays == [0.5, 1] and calls == [ME] + [calls[1]] * 3


def test_retry_resumes_same_page(graph):
    read, calls, _, responses, delays = graph
    responses.extend([(200, FIRST), (400, failure(80001)), (200, {"data": []})])
    assert read() == FIRST["data"]
    assert delays == [0.5] and calls[2] == calls[3]


def test_transport_errors_never_reach_diagnostics(graph):
    read, _, _, responses, _ = graph
    responses.extend([(200, OSError(NEXT))] * 3)
    read(error="provider")
