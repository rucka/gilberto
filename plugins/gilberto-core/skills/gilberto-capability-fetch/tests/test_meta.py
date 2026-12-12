import hashlib
import json

import pytest

from fetch_helpers import SCRIPT, block

PAGE = "123456789"
STATE = "anatomy/playbooks/work/sources/meta/_state.json"

# Fetch runs the installed reader in a subprocess. Keep credential lookup in
# its temporary HOME and replace only the Graph transport there.
GRAPH = """
import http.client
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

class Graph:
    def __init__(self, host, timeout):
        assert host == "graph.facebook.com"

    def request(self, method, path, headers):
        assert method == "GET" and headers["Authorization"] == "Bearer fixture-token"
        Path(os.environ["HOME"], "requested").touch()
        self.url = urlsplit(path)

    def getresponse(self):
        self.status = 200
        return self

    def read(self):
        if self.url.path == "/v27.0/me":
            return b'{"id":"123456789"}'
        assert self.url.path == "/v27.0/123456789/published_posts"
        pages = json.loads(os.environ["GRAPH_PAGES"])
        return json.dumps(pages[int("after" in parse_qs(self.url.query))]).encode()

    def close(self):
        pass

http.client.HTTPSConnection = Graph
"""


def post(n):
    return {"id": f"{PAGE}_{n}", "created_time": "2026-11-02T12:30:00+0000",
            "permalink_url": f"https://www.facebook.com/{PAGE}/posts/{n}", "message": f"Post {n}"}


@pytest.fixture
def capture(fetch, source, tmp_path):
    fetch.mod.SKILLS = str(SCRIPT.parents[1])
    anatomy = fetch.root / "anatomy"
    anatomy.mkdir()
    (anatomy / "plugins.md").write_text("| connector-social | 0.0.0 | today | yes | |\n")
    (tmp_path / "sitecustomize.py").write_text(GRAPH)
    secret = tmp_path / ".config/gilberto/secrets/meta/editorial.env"
    secret.parent.mkdir(parents=True)
    secret.write_text('GILBERTO_SECRET="fixture-token"\n')
    secret.chmod(0o600)

    def run(*pages, **fields):
        source("work", "meta", block(PAGE, provider="meta", **fields))
        code, result, err = fetch("--pillar=work", "--source=meta", env={
            "HOME": str(tmp_path), "PATH": str(tmp_path), "PYTHONPATH": str(tmp_path),
            "GILBERTO_UNATTENDED": "1", "GILBERTO_UTILITY_PATH": "", "GRAPH_PAGES": json.dumps(pages),
        })
        assert code == int(bool(result["errors"]))
        assert "fixture-token" not in json.dumps(result) + err
        return result

    return run


def assert_auth_recovery(error):
    assert (error["code"], error["utility_code"]) == ("UTILITY_ERROR", "auth")
    fix = error["fix"].lower()
    assert "page grant" in fix and "renew" in fix and "token" in fix


def test_overlap_replay_and_second_page_denial(fetch, capture):
    from _lib import frontmatter

    root = fetch.root
    state = root / STATE
    paging = {"next": "https://example.invalid", "cursors": {"after": "cursor"}}
    pages = [{"data": [post(1)], "paging": paging}, {"data": [post(1), post(2)]}]
    first, second = capture(*pages, profile="editorial")["written"]
    assert json.loads(state.read_text()) == {PAGE: {"fetched": [PAGE + "_1", PAGE + "_2"]}}
    for n, path in enumerate([first, second], 1):
        assert path.startswith("_ingest/") and path.endswith(".md")
        fm, body = frontmatter.parse((root / path).read_text())
        assert fm["source_profile"] == "meta:editorial" and fm["created"] == "2026-11-02"
        assert post(n)["permalink_url"] in body and post(n)["message"] in body
    (root / first).write_text("Local edit\n")

    def snapshot():
        return {p: (hashlib.sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns)
                for p in (state, *(root / "_ingest").iterdir())}

    before = snapshot()
    replay = capture(*pages, profile="editorial")
    assert not replay["written"] and {s["reason"] for s in replay["skipped"]} == {"already-fetched"}
    assert snapshot() == before
    denial = capture({"data": [post(3)], "paging": paging},
                     {"error": {"code": 283, "message": "fixture-token"}}, profile="editorial")
    error, = denial["errors"]
    assert_auth_recovery(error)
    assert not denial["written"] and snapshot() == before


@pytest.mark.parametrize("binding", ["explicit", "folder", "default"])
def test_profile_precedence(fetch, capture, binding):
    from _lib import frontmatter

    root = fetch.root
    default = "editorial" if binding == "default" else "other"
    (root / "anatomy/preferences.md").write_text(f"## Integrations\nmeta: {default}\n")
    fields = {"target": "work/plan"}
    if binding != "default":
        folder = root / fields["target"]
        folder.mkdir(parents=True)
        (folder.parent / "work.md").write_text("---\nconnectors: {meta: other}\n---\n")
        nearest = "editorial" if binding == "folder" else "other"
        (folder / "plan.md").write_text(f"---\nconnectors: {{meta: {nearest}}}\n---\n")
    if binding == "explicit":
        fields["profile"] = "editorial"
    path, = capture({"data": [post(1)]}, **fields)["written"]
    assert frontmatter.parse((root / path).read_text())[0]["source_profile"] == "meta:editorial"


def test_post_text_stays_literal_in_the_vault(fetch, capture):
    from _lib import frontmatter

    text = "Launch\r\n![image](https://example.invalid/pixel)\n![[private]]"
    path, = capture({"data": [dict(post(1), message=text)]}, profile="editorial")["written"]
    _, body = frontmatter.parse((fetch.root / path).read_text())
    assert "\n    Launch\n    ![image](https://example.invalid/pixel)\n    ![[private]]" in body


def test_unresolved_and_missing_secret_do_not_connect(fetch, capture, tmp_path):
    error, = capture()["errors"]
    assert error["code"] == "PROFILE_UNRESOLVED"
    error, = capture(profile="missing")["errors"]
    assert_auth_recovery(error)
    assert not (tmp_path / "requested").exists()
    assert not (fetch.root / STATE).exists() and not (fetch.root / "_ingest").exists()
