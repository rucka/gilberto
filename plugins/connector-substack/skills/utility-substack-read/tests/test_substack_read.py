import importlib.util
import io
import json
import socket
import ssl
from pathlib import Path

import pytest

URL = "https://news.substack.com/feed"
POST = "https://news.substack.com/p/one"
EMPTY = b'<rss version="2.0"><channel/></rss>'


def response(status=200, body=EMPTY, location=None):
    headers = f"Location: {location}\r\n" if location else ""
    return f"HTTP/1.1 {status} Test\r\n{headers}Content-Length: {len(body)}\r\n\r\n".encode() + body


@pytest.fixture
def feed(monkeypatch, capsys):
    requests, replies, delays = [], [], []

    class Stream:
        def sendall(self, data):
            requests.append(data)

        def makefile(self, mode):
            return io.BytesIO(replies.pop(0))

        def close(self):
            pass

    def resolve(host, port, *args, **kwargs):
        address = {"news.substack.com": "1.1.1.1", "alias.example": "8.8.8.8"}.get(host, "127.0.0.1")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    def connect(address, *args, **kwargs):
        # Connect to the checked address, without resolving the hostname again.
        assert address in (("1.1.1.1", 443), ("8.8.8.8", 443))
        if replies[0] == "timeout":
            raise TimeoutError
        return Stream()

    def wrap(ctx, sock, server_hostname=None, **kwargs):
        assert ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED
        assert server_hostname in ("news.substack.com", "alias.example")
        return sock

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", connect)
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", wrap)
    skill = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("substack_read", skill / "script.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    retry = reader.connector.retry
    monkeypatch.setattr(reader.connector, "retry", lambda fn, **kw: retry(fn, sleep=delays.append))

    def run(*responses, url=URL, error=None):
        replies.extend(responses)
        code = reader.connector.run_utility(reader._run, [f"--url={url}", "--profile=news"], {"GILBERTO_UNATTENDED": "1"})
        out, err = capsys.readouterr()
        assert "secret" not in out + err
        assert code == (1 if error else 0), out
        data = json.loads(out)
        if error:
            assert data["errors"][0]["code"] == error and "items" not in data
        return data

    return run, requests, delays


def test_citations(feed):
    run, requests, _ = feed
    rss = f"""<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
    <item><guid isPermaLink="false">a</guid><title>Fish &amp; Chips</title><link>{POST}</link>
    <pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate><description>Summary</description>
    <content:encoded><![CDATA[<p>First &amp; <strong>last</strong></p>]]></content:encoded></item>
    <item><title>Two</title><link>{POST}2</link><pubDate>Tue, 03 Nov 2026 10:00:00 GMT</pubDate>
    <description>Excerpt…</description></item>
    <item><guid>https://news.substack.com/p/no-link</guid></item>
    <item><link>javascript:void(0)</link></item><item><link>relative</link></item>
    </channel></rss>""".encode()
    one, two = run(response(body=rss))["items"]
    assert one == {"id": "a", "markdown": f"""---
title: "Fish & Chips"
type: "intelligence-source"
source: "{POST}"
created: "2026-11-02"
source_profile: "substack:news"
---
First & last
"""}
    assert two["id"] == POST + "2"
    assert two["markdown"].endswith("\nExcerpt…\n")
    request, = requests
    assert request.startswith(b"GET /feed HTTP/1.1\r\nHost: news.substack.com\r\n")
    assert b"Authorization" not in request and b"Cookie" not in request


@pytest.mark.parametrize("html, expected", [
    ("<p></p>", "Summary excerpt"),
    ("<table><tr><th>A</th><th>B</th></tr><tr><td>12</td><td>34</td></tr></table>", "A\tB\n12\t34"),
    ("<table><tr><td>12<td>34</tr></table>", "12\t34"),
    ("<table><tr><th>A<th>B<tr><td>12<td>34</table>", "A\tB\n12\t34"),
])
def test_post_text(feed, html, expected):
    run, _, _ = feed
    rss = f"""<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
    <item><link>{POST}</link><pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate>
    <description><![CDATA[<p>Summary excerpt</p>]]></description>
    <content:encoded><![CDATA[{html}]]></content:encoded></item>
    </channel></rss>""".encode()
    item, = run(response(body=rss))["items"]
    assert item["markdown"].endswith(f"\n{expected}\n")


def test_redirect_empty_channel(feed):
    run, requests, _ = feed
    assert run(response(301, location="https://alias.example/feed"), response()) == {"items": []}
    assert len(requests) == 2 and b"Host: alias.example" in requests[1]


def test_rejects_site_local_ipv6_before_connecting(feed, monkeypatch):
    run, _, _ = feed
    attempts = []

    def resolve(host, port, **kwargs):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("fec0::1", port, 0, 0))]

    def connect(address, **kwargs):
        attempts.append(address)
        raise ValueError("unexpected connection attempt")

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", connect)
    run(error="provider")
    assert attempts == []


@pytest.mark.parametrize("url", [
    "http://news.substack.com/feed", "https://secret@news.substack.com/feed",
    URL + "?token=secret", "https://127.0.0.1/feed", "https://[::1]/feed",
    "https://private.example/feed", "https://news.substack.com/p/article",
])
def test_rejects_unsafe_requests_and_redirects(feed, url):
    run, requests, _ = feed
    run(url=url, error="provider")
    assert not requests
    run(response(302, location=url), error="provider")
    assert len(requests) == 1


@pytest.mark.parametrize("body", [
    b"https://alias.example/feed", b"<html/>", b"<rss/>",
    b'<rss version="2.0"><channel><item><link>https://example.com/a</link></item>',
])
def test_rejects_unreadable_or_partial_feeds(feed, body):
    run, requests, _ = feed
    run(response(body=body), error="provider")
    assert len(requests) == 1


@pytest.mark.parametrize("status, code", [(404, "not-found"), (410, "not-found"), (429, "rate-limit"),
                                         (503, "provider"), ("timeout", "provider")])
def test_errors(feed, status, code):
    run, _, delays = feed
    reply = "timeout" if status == "timeout" else response(status)
    run(reply, reply, reply, error=code)
    assert delays == ([] if status in (404, 410) else [0.5, 1.0])


def test_transient_recovery(feed):
    run, _, delays = feed
    assert run(response(503), response(429), response()) == {"items": []}
    assert delays == [0.5, 1.0]
