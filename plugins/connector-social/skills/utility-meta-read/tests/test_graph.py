import http.client
import json
import runpy
import sys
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


@pytest.mark.parametrize("status,code", [(429, 4), (400, 80001), (403, 80001)])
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


POST = {
    "id": f"{PAGE}_1",
    "permalink_url": f"https://www.facebook.com/{PAGE}/posts/1",
    "created_time": "2024-02-29T13:14:15+0000",
    "message": "---\ncreated: 1900-01-01\ntags: [forged]\n---\nLaunch day 🎉",
}
TEXTLESS = {
    "id": f"{PAGE}_2",
    "permalink_url": f"https://www.facebook.com/story.php?story_fbid=2&id={PAGE}",
    "created_time": "2024-03-01T10:00:00+0000",
}


@pytest.fixture
def capture(graph, monkeypatch, capsys):
    _, _, _, responses, _ = graph
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url={PAGE}", "--profile=work"])

    def run(*pages, status=0):
        responses.extend((200, page) for page in pages)
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        assert exit.value.code == status and not responses
        assert TOKEN not in out + err and "elsewhere.invalid" not in out + err
        assert "private-value" not in out + err
        return json.loads(out)

    return run


def test_linked_notes_preserve_publication_dates_and_isolate_message(capture):
    from _lib import frontmatter

    result = capture({"data": [POST], "paging": FIRST["paging"]}, {"data": [TEXTLESS]})
    assert set(result) == {"items"}
    for item, post in zip(result["items"], [POST, TEXTLESS], strict=True):
        assert set(item) == {"id", "markdown"} and item["id"] == post["id"]
        meta, body = frontmatter.parse(item["markdown"])
        link = post["permalink_url"]
        assert meta["type"] == "intelligence-source" and meta["source"] == link
        assert meta["source_profile"] == "meta:work" and "tags" not in meta
        assert meta["created"] == post["created_time"][:10]
        assert f"]({link})" in body or f"<{link}>" in body
        if "message" in post:
            assert "Launch day 🎉" in body and "1900-01-01" in body


def test_empty_page_emits_no_notes(capture):
    assert capture({"data": []}) == {"items": []}


@pytest.mark.parametrize("bad", [
    None,
    {k: v for k, v in TEXTLESS.items() if k != "id"},
    {k: v for k, v in TEXTLESS.items() if k != "permalink_url"},
    dict(TEXTLESS, id=" "),
    dict(TEXTLESS, message=["private-value"]),
    dict(TEXTLESS, created_time="2024-02-31T12:00:00+0000"),
    dict(TEXTLESS, permalink_url="https://facebook.com.invalid/private-value"),
    dict(TEXTLESS, permalink_url="https://private-value@www.facebook.com/posts/2"),
    dict(TEXTLESS, permalink_url="https://facebook.com/posts/2?access_token=private-value"),
    dict(TEXTLESS, permalink_url="https://facebook.com/posts/2#access_token=private-value"),
])
def test_malformed_later_post_rejects_entire_capture(capture, bad):
    result = capture({"data": [POST], "paging": FIRST["paging"]}, {"data": [bad]}, status=1)
    assert set(result) == {"errors"}
    problem, = result["errors"]
    assert problem["code"] == "provider"
