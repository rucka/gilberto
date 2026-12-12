"""Read a complete, single-day CalDAV snapshot without following redirects."""
import base64
import http.client
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import UTC
from pathlib import Path
from urllib.parse import urlsplit

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector, secrets
from _lib.connector import ConnectorError

LIMIT = 16 * 1024 * 1024
DAV = "{DAV:}"
CAL = "{urn:ietf:params:xml:ns:caldav}"
AUTH_FIX = "Check the profile's stored username:password and calendar access."
PROVIDER_FIX = "Check the HTTPS calendar collection URL and retry a complete read."
QUERY = """<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
  <d:prop><c:calendar-data/></d:prop>
  <c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">
    <c:time-range start="{:%Y%m%dT%H%M%SZ}" end="{:%Y%m%dT%H%M%SZ}"/>
  </c:comp-filter></c:comp-filter></c:filter>
</c:calendar-query>"""


def _authorization(ref):
    try:
        value = secrets.resolve(ref)
        username, _, password = value.partition(":")
        if not username or not password:
            raise ValueError
        return "Basic " + base64.b64encode(value.encode()).decode()
    except (ConnectorError, OSError, ValueError, AttributeError):
        raise ConnectorError("auth", fix=AUTH_FIX) from None


def _report(url, headers, body):
    client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    conn = client(url.hostname, url.port, timeout=20)
    try:
        conn.request("REPORT", url.path or "/", body, headers)
        response = conn.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", fix=AUTH_FIX)
        if response.status == 404:
            raise ConnectorError("not-found", fix="Check the configured calendar collection URL.")
        if response.status == 429:
            raise ConnectorError("rate-limit", fix="Wait before refreshing this calendar again.")
        if response.status in (408, 500, 502, 503, 504):
            raise OSError
        if response.status != 207:
            raise ValueError
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT or response.length:
            raise ValueError
        return data
    finally:
        conn.close()


class _CalendarXML(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError


def _snapshot(data):
    root = ET.fromstring(data, parser=ET.XMLParser(target=_CalendarXML()))
    if root.tag != DAV + "multistatus" or (root.text or "").strip():
        raise ValueError
    resources = []
    for member in root:
        if member.tag != DAV + "response" or member.find(DAV + "status") is not None:
            raise ValueError
        href, = member.findall(DAV + "href")
        propstat, = member.findall(DAV + "propstat")
        status, = propstat.findall(DAV + "status")
        event, = propstat.findall(DAV + "prop/" + CAL + "calendar-data")
        if not re.fullmatch(r"HTTP/\d+(?:\.\d+)? 200(?: .*)?", (status.text or "").strip()):
            raise ValueError
        if not (href.text or "").strip() or len(event) or not (event.text or "").strip():
            raise ValueError
        resources.append(event.text)
    return resources


def read_calendar(url, secret_ref, start, end):
    try:
        target = urlsplit(url)
        if not target.hostname or target.username is not None or target.query or target.fragment:
            raise ValueError
        local = target.scheme == "http" and target.hostname in ("127.0.0.1", "::1", "localhost")
        if target.scheme != "https" and not local:
            raise ValueError
        body = QUERY.format(start.astimezone(UTC), end.astimezone(UTC)).encode()
        headers = {"Authorization": _authorization(secret_ref), "Depth": "1", "Content-Type": "application/xml"}
        return _snapshot(connector.retry(lambda: _report(target, headers, body)))
    except (OSError, http.client.HTTPException, ValueError, ET.ParseError, LookupError):
        raise ConnectorError("provider", fix=PROVIDER_FIX) from None
