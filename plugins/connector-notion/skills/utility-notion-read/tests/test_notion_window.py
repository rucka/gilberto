import http.client
import json
import runpy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "gilberto-core/skills"))
SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
TOKEN = "synthetic-private-token"
DAY = "2026-12-20"


def pid(n):
    return f"e6a77e3b-1135-4ebe-9f48-52b54d8c{n:04d}"


def page(n, edited, title="Plan", url=None):
    return {"object": "page", "id": pid(n), "url": url or "https://www.notion.so/acme/Plan-" + pid(n).replace("-", ""),
            "last_edited_time": edited, "in_trash": False,
            "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}}}


def search(*pages, cursor=None):
    return {"object": "list", "results": list(pages), "has_more": bool(cursor), "next_cursor": cursor}


def blocks(text="Ship Friday."):
    block = {"object": "block", "id": pid(9000), "type": "paragraph", "has_children": False,
             "paragraph": {"rich_text": [{"plain_text": text}]}}
    return {"object": "list", "results": [block], "has_more": False, "next_cursor": None}


@pytest.fixture
def win(monkeypatch, tmp_path, capsys):
    from _lib import scopes, secrets

    requests, replies = [], []
    config = tmp_path / "anatomy/integrations/notion/work.md"
    config.parent.mkdir(parents=True)
    config.write_text("---\nscope: team\n---\n")
    (tmp_path / scopes.REGISTRY).write_text(scopes.HEADER + scopes.row("team", "folder", False, "reference", ["notion:work"]))
    monkeypatch.setenv("GILBERTO_ROOT", str(tmp_path))
    monkeypatch.setattr(secrets, "get", lambda provider, profile: TOKEN)

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.notion.com"

        def request(self, method, path, body=None, headers=None):
            assert headers["Authorization"] == f"Bearer {TOKEN}"
            requests.append((method, path, json.loads(body) if body else None))

        def getresponse(self):
            self.data = replies.pop(0)
            self.status = self.data if isinstance(self.data, int) else 200
            return self

        def getheader(self, name, default=None):
            return default

        def read(self):
            return json.dumps(self.data if self.status == 200 else {"message": TOKEN}).encode()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def invoke(*responses, argv=("--window", DAY, "--profile", "work")):
        replies.extend(responses)
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
        code = 0
        try:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        except SystemExit as exc:
            code = exc.code
        out, err = capsys.readouterr()
        assert TOKEN not in out + err
        return code, json.loads(out)

    return invoke, requests


def test_window_returns_only_pages_edited_that_day_read_only(win):
    invoke, requests = win
    code, out = invoke(
        search(page(1, f"{DAY}T18:00:00.000Z", "Late"), page(2, f"{DAY}T09:00:00.000Z"), page(3, "2026-12-19T23:00:00.000Z")),
        blocks(), blocks())
    assert code == 0
    assert [i["id"] for i in out["items"]] == [pid(1).replace("-", ""), pid(2).replace("-", "")]
    first = out["items"][0]
    assert first["revision"] == f"{DAY}T18:00:00.000Z" and first["url"].startswith("https://www.notion.so/")
    assert "Friday" in first["markdown"] and "Late" in first["markdown"]
    posts = [r for r in requests if r[0] == "POST"]
    assert [p[1] for p in posts] == ["/v1/search"]
    assert posts[0][2]["filter"] == {"property": "object", "value": "page"}
    assert posts[0][2]["sort"] == {"direction": "descending", "timestamp": "last_edited_time"}
    assert {r[0] for r in requests} == {"GET", "POST"}


def test_window_pages_through_search_until_older_day(win):
    invoke, requests = win
    code, out = invoke(search(page(1, f"{DAY}T10:00:00.000Z"), cursor="c1"), search(page(2, f"{DAY}T08:00:00.000Z"), page(3, "2026-12-18T08:00:00.000Z")), blocks(), blocks())
    assert code == 0 and len(out["items"]) == 2
    assert [r[2].get("start_cursor") for r in requests if r[0] == "POST"] == [None, "c1"]


def test_window_accepts_slugged_app_link_returned_by_search(win):
    invoke, _ = win
    link = "https://app.notion.com/p/Plan-Notes-" + pid(1).replace("-", "")
    code, out = invoke(search(page(1, f"{DAY}T10:00:00.000Z", url=link)), blocks())
    assert code == 0 and out["items"][0]["url"] == link and out["items"][0]["id"] == pid(1).replace("-", "")


@pytest.mark.parametrize("link", [
    "https://evil.example/p/Plan-" + pid(1).replace("-", ""),
    "http://app.notion.com/p/Plan-" + pid(1).replace("-", ""),
    "https://app.notion.com/p/Plan-" + pid(2).replace("-", ""),
    "https://app.notion.com@evil.example/p/" + pid(1).replace("-", ""),
])
def test_window_rejects_foreign_or_mismatched_links(win, link):
    invoke, _ = win
    code, out = invoke(search(page(1, f"{DAY}T10:00:00.000Z", url=link)), blocks())
    assert code == 1 and out["errors"][0]["code"] == "provider"


def test_window_bounds_half_open_instants(win):
    invoke, requests = win
    s, e = "2026-12-20T23:00:00Z", "2026-12-21T23:00:00Z"
    code, out = invoke(
        search(page(1, "2026-12-21T23:00:00.000Z"), page(2, "2026-12-21T22:59:59.999Z"), page(3, "2026-12-20T23:00:00.000Z"), page(4, "2026-12-20T22:59:59.999Z")),
        blocks(), blocks(),
        argv=("--window", "2026-12-21", "--window-start", s, "--window-end", e, "--profile", "work"))
    assert code == 0 and [i["id"] for i in out["items"]] == [pid(2).replace("-", ""), pid(3).replace("-", "")]


@pytest.mark.parametrize("extra", [("--window-start", "2026-12-20T23:00:00Z"), ("--window-start", "x", "--window-end", "y"), ("--window-start", "2026-12-21T00:00:00Z", "--window-end", "2026-12-20T00:00:00Z")])
def test_window_bounds_must_be_valid_pair(win, extra):
    invoke, requests = win
    code, out = invoke(argv=("--window", DAY, *extra, "--profile", "work"))
    assert code == 1 and out["errors"][0]["code"] == "provider" and requests == []


def test_window_empty_day(win):
    invoke, _ = win
    code, out = invoke(search(page(1, "2026-12-01T10:00:00.000Z")))
    assert code == 0 and out == {"items": []}


def test_window_skips_trashed_and_caps_pages(win):
    invoke, _ = win
    trashed = dict(page(1, f"{DAY}T23:00:00.000Z"), in_trash=True)
    many = [page(n, f"{DAY}T10:00:00.000Z") for n in range(2, 40)]
    code, out = invoke(search(trashed, *many), *[blocks() for _ in range(20)])
    assert code == 0 and len(out["items"]) == 20 and pid(1).replace("-", "") not in [i["id"] for i in out["items"]]


@pytest.mark.parametrize("argv", [
    ("--profile", "work"),
    ("--window", DAY, "--url", "https://www.notion.so/acme/Plan-" + pid(1).replace("-", ""), "--profile", "work"),
    ("--window", "yesterday", "--profile", "work"),
])
def test_window_requires_exactly_one_mode_and_valid_date(win, argv):
    invoke, requests = win
    code, out = invoke(argv=argv)
    assert code == 1 and out["errors"][0]["code"] == "provider" and requests == []


def test_window_auth_failure_is_redacted(win):
    invoke, _ = win
    code, out = invoke(401)
    assert code == 1 and out["errors"][0]["code"] == "auth"
