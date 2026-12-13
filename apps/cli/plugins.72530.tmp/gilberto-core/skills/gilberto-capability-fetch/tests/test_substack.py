import json

import pytest

from _lib import frontmatter
from fetch_helpers import SCRIPT, block

NEWS = "https://news.substack.com/feed"
SECOND = "https://second.substack.com/feed"
OFFLINE_TRANSPORT = r"""
import io
import os
import sys
import socket
import ssl
from pathlib import Path


def block_network(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise AssertionError(f"unexpected network call: {event}")


class Stream:
    def sendall(self, data):
        assert data.startswith(b"GET /feed HTTP/1.1\r\n")

    def makefile(self, mode):
        return io.BytesIO(self.response)

    def close(self):
        pass


def wrap(context, stream, server_hostname):
    fixture = Path(os.environ["SUBSTACK_FIXTURES"]) / server_hostname
    fixture.with_suffix(".called").touch()
    body = fixture.read_bytes() if fixture.is_file() else b""
    status = "200 OK" if body else "404 Not Found"
    stream.response = f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body
    return stream


sys.addaudithook(block_network)
socket.getaddrinfo = lambda host, port, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]
socket.create_connection = lambda *a, **kw: Stream()
ssl.SSLContext.wrap_socket = wrap
"""


@pytest.fixture
def capture(fetch, source, tmp_path):
    fetch.mod.SKILLS = str(SCRIPT.parents[1])
    anatomy = fetch.root / "anatomy"
    anatomy.mkdir()
    (anatomy / "plugins.md").write_text("| connector-substack | 0.0.0 | today | yes |\n")
    (tmp_path / "sitecustomize.py").write_text(OFFLINE_TRANSPORT)
    env = {"HOME": str(tmp_path), "GILBERTO_UNATTENDED": "1", "PYTHONPATH": str(tmp_path),
           "SUBSTACK_FIXTURES": str(tmp_path), "GILBERTO_UTILITY_PATH": ""}

    def run(*blocks):
        source("intelligence", "newsletter", *blocks)
        code, result, _ = fetch(env=env)
        assert code == int(bool(result["errors"]))
        return result

    return run


def serve(tmp_path, *posts, host="news.substack.com", published="Mon, 02 Nov 2026 10:00:00 GMT"):
    date = f"<pubDate>{published}</pubDate>" if published else ""
    items = "".join(
        f'<item><guid isPermaLink="false">{title[0]}</guid><title>{title}</title>'
        f'<link>https://{host}/p/{title[0]}</link>{date}'
        '<description>&lt;p&gt;Excerpt&lt;/p&gt;</description></item>' for title in posts
    )
    (tmp_path / host).write_text(f'<rss version="2.0"><channel>{items}</channel></rss>')


def test_implicit_table_cells(fetch, capture, tmp_path):
    (tmp_path / "news.substack.com").write_text("""<rss version="2.0"><channel><item>
    <link>https://news.substack.com/p/A</link><pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate>
    <description><![CDATA[<table><tr><td>12<td>34</tr></table>]]></description>
    </item></channel></rss>""")
    path, = capture(block(NEWS, provider="substack", profile="news"))["written"]
    _, body = frontmatter.parse((fetch.root / path).read_text())
    assert body.strip() == "12\t34"


@pytest.mark.parametrize("published", ["unknown", None])
def test_retry_after_unavailable_date(fetch, capture, tmp_path, published):
    news = block(NEWS, provider="substack", profile="news")
    state = fetch.root / "anatomy/playbooks/intelligence/sources/newsletter/_state.json"
    serve(tmp_path, "A", published=published)
    result = capture(news)
    assert not result["written"] and not state.exists()
    error, = result["errors"]
    assert (error["code"], error["utility_code"]) == ("UTILITY_ERROR", "provider")

    serve(tmp_path, "A")
    path, = capture(news)["written"]
    assert frontmatter.parse((fetch.root / path).read_text())[0]["created"] == "2026-11-02"
    assert json.loads(state.read_text()) == {NEWS: {"fetched": ["A"]}}
    assert not capture(news)["written"]


def test_replay_and_recovery(fetch, capture, tmp_path):
    root = fetch.root
    state = root / "anatomy/playbooks/intelligence/sources/newsletter/_state.json"
    news = block(NEWS, provider="substack", profile="news")
    second = block(SECOND, provider="substack", profile="second")

    def snapshot():
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in [state, *(root / "_ingest").iterdir()]}

    serve(tmp_path, "A", "B")
    a, b = capture(news)["written"]
    assert a.startswith("_ingest/") and a.endswith(".md")
    fields, body = frontmatter.parse((root / a).read_text())
    assert fields == {"title": "A", "type": "intelligence-source", "source": "https://news.substack.com/p/A",
                      "created": "2026-11-02", "source_profile": "substack:news"}
    assert body.strip() == "Excerpt"
    before = snapshot()
    assert json.loads(state.read_text()) == {NEWS: {"fetched": ["A", "B"]}}

    for code in ("not-found", "provider"):
        feed = tmp_path / "news.substack.com"
        if code == "not-found":
            feed.unlink()
        else:
            feed.write_text("<rss><channel><item>")
        error, = capture(news)["errors"]
        assert (error["url"], error["code"], error["utility_code"]) == (NEWS, "UTILITY_ERROR", code)
        assert snapshot() == before

    serve(tmp_path, "B", "A edited", "C", "C")
    c, = capture(news)["written"]
    after = snapshot()
    assert set(after) == {state, root / a, root / b, root / c}
    assert all(after[root / p] == before[root / p] for p in (a, b))
    assert not capture(news)["written"] and snapshot() == after
    serve(tmp_path, "A", host="second.substack.com")
    other, = capture(news, second)["written"]
    assert other != a
    assert json.loads(state.read_text()) == {NEWS: {"fetched": ["A", "B", "C"]}, SECOND: {"fetched": ["A"]}}


@pytest.mark.parametrize("explicit, folder, default, expected", [
    ("direct", "near", "global", "direct"),
    (None, "near", "global", "near"),
    (None, None, "global", "global"),
    (None, None, None, None),
])
def test_profile_before_request(fetch, capture, tmp_path, explicit, folder, default, expected):
    root = fetch.root
    target = root / "projects/news"
    target.mkdir(parents=True)
    if default:
        (root / "anatomy/preferences.md").write_text(f"## Integrations\nsubstack: {default}\n")
    if folder:
        for directory, name in [(target, folder), (target.parent, "outer")]:
            (directory / f"{directory.name}.md").write_text(f"---\nconnectors: {{substack: {name}}}\n---\n")
    serve(tmp_path, "A")
    fields = {"profile": explicit} if explicit else {}
    result = capture(block(NEWS, provider="substack", target="projects/news", **fields))
    if expected:
        path, = result["written"]
        assert frontmatter.parse((root / path).read_text())[0]["source_profile"] == f"substack:{expected}"
    else:
        assert result["errors"][0]["code"] == "PROFILE_UNRESOLVED"
        assert not list(tmp_path.glob("*.called"))
