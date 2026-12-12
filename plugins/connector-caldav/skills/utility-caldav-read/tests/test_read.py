import base64
import runpy
import socket
import sys
import threading
import xml.etree.ElementTree as ET
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL.parents[2] / "gilberto-core/skills"))
from _lib import secrets
from _lib.connector import ConnectorError

REF = "keychain:gilberto/caldav/work"
PASSWORD = "secret:password"
AUTH = "Basic " + base64.b64encode(f"alice:{PASSWORD}".encode()).decode()
ROME = ZoneInfo("Europe/Rome")
START = datetime(2026, 3, 29, tzinfo=ROME)
END = datetime(2026, 3, 30, tzinfo=ROME)
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav"}
EVENT = "BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR"
MEMBER = f"""<d:response><d:href>/work/a.ics</d:href><d:propstat>
<d:prop><c:calendar-data>{EVENT}</c:calendar-data></d:prop>
<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"""


def snapshot(members=""):
    return f'<d:multistatus xmlns:d="DAV:" xmlns:c="{NS["c"]}">{members}</d:multistatus>'


@pytest.fixture
def calendar(monkeypatch):
    def resolve(ref):
        assert ref == REF
        return f"alice:{PASSWORD}"

    monkeypatch.setattr(secrets, "resolve", resolve)

    class Handler(BaseHTTPRequestHandler):
        def do_REPORT(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.requests.append((self.path, self.headers, body))
            status, data = server.responses[0]
            if len(server.responses) > 1:
                server.responses.pop(0)
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/other/")
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(data.encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.url = f"http://127.0.0.1:{server.server_port}/work/"
        server.requests, server.responses = [], [(207, snapshot())]
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def read(url):
    return runpy.run_path(str(SKILL / "script.py"))["read_calendar"](url, REF, START, END)


def test_one_collection_report_across_dst(calendar):
    second = MEMBER.replace("a.ics", "b.ics").replace("VERSION:2.0", "VERSION:2.0\nX-NAME:Two")
    calendar.responses = [(207, snapshot(MEMBER + second))]
    assert read(calendar.url) == [EVENT, EVENT.replace("VERSION:2.0", "VERSION:2.0\nX-NAME:Two")]
    (path, headers, body), = calendar.requests
    assert path == "/work/" and headers["Depth"] == "1"
    assert headers["Authorization"] == AUTH
    root = ET.fromstring(body)
    assert root.tag == f'{{{NS["c"]}}}calendar-query'
    assert root.find("d:prop/c:calendar-data", NS) is not None
    window = root.find("c:filter/c:comp-filter[@name='VCALENDAR']/c:comp-filter[@name='VEVENT']/c:time-range", NS)
    assert window.attrib == {"start": "20260328T230000Z", "end": "20260329T220000Z"}


def test_retry_transient_failure_then_accept_complete_empty_snapshot(calendar):
    calendar.responses = [(503, "unavailable"), (207, snapshot())]
    assert read(calendar.url) == []
    assert [r[0] for r in calendar.requests] == ["/work/", "/work/"]


@pytest.mark.parametrize("status, code", [(401, "auth"), (404, "not-found"), (429, "rate-limit"), (307, "provider")])
def test_failure_never_follows_redirect_or_exposes_credentials(calendar, status, code, capsys):
    calendar.responses = [(status, "private response")]
    with pytest.raises(ConnectorError) as error:
        read(calendar.url)
    assert error.value.code == code and error.value.extra["fix"]
    assert len(calendar.requests) == (3 if status == 429 else 1)
    captured = capsys.readouterr()
    output = str(error.value.as_dict()) + captured.out + captured.err
    for private in (AUTH, PASSWORD, "private response", "alice"):
        assert private not in output


@pytest.mark.parametrize("body", [
    "<broken>",
    "<html/>",
    snapshot(MEMBER + "<d:response/>"),
    snapshot(MEMBER + MEMBER.replace("a.ics", "b.ics").replace("200 OK", "404 Not Found")),
    snapshot(MEMBER.replace(EVENT, "")),
    snapshot(MEMBER.replace("<d:status>HTTP/1.1 200 OK</d:status>", "")),
    snapshot(MEMBER + "<d:response><d:href>/work/</d:href><d:status>HTTP/1.1 507 Insufficient Storage</d:status></d:response>"),
], ids=["malformed", "wrong-root", "missing-member", "failed-property", "empty-data", "missing-status", "truncated"])
def test_incomplete_response_never_returns_a_partial_snapshot(calendar, body):
    calendar.responses = [(207, body)]
    with pytest.raises(ConnectorError) as error:
        read(calendar.url)
    assert error.value.code == "provider"


def test_rejects_embedded_credentials_before_report(calendar):
    with pytest.raises(ConnectorError):
        read(calendar.url.replace("://", "://alice:private@"))
    assert not calendar.requests


def test_rejects_remote_cleartext_before_connecting(calendar, monkeypatch):
    def no_connection(*args, **kwargs):
        pytest.fail("unexpected network connection")

    monkeypatch.setattr(socket, "create_connection", no_connection)
    with pytest.raises(ConnectorError) as error:
        read("http://calendar.example/work/")
    assert error.value.code == "provider"
