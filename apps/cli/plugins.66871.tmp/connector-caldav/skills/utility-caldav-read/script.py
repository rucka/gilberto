"""Read a complete, single-day CalDAV snapshot without following redirects."""
import base64
import http.client
import os
import re
import runpy
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

SKILL = Path(__file__).resolve().parent
CORE = Path(os.environ.get("GILBERTO_CORE_SKILLS") or SKILL.parents[2] / "gilberto-core/skills")
sys.path[:0] = [str(CORE), str(SKILL)]
try:
    from _lib import connector, integrations, plugins, result, secrets, vault_io
    from _lib.connector import ConnectorError
except ImportError:
    print('{"errors":[{"code":"provider","fix":"Set GILBERTO_CORE_SKILLS to the core skills directory."}]}')
    sys.exit(1)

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
        # Servers may use any zone for floating dates. Cover all UTC offsets
        # around the requested date, then select the local day in normalize().
        pad = timedelta(days=1)
        body = QUERY.format(start.replace(tzinfo=UTC) - pad, end.replace(tzinfo=UTC) + pad).encode()
        headers = {"Authorization": _authorization(secret_ref), "Depth": "1", "Content-Type": "application/xml"}
        return _snapshot(connector.retry(lambda: _report(target, headers, body)))
    except (OSError, http.client.HTTPException, ValueError, ET.ParseError, LookupError):
        raise ConnectorError("provider", fix=PROVIDER_FIX) from None


def _configuration(root, args):
    if any(row["plugin"] == "connector-caldav" and not row["enabled"] for row in plugins.rows(root)):
        raise ConnectorError("provider", fix="Enable connector-caldav before reading.")
    try:
        profile = integrations.resolve_profile(root, args.target, "caldav", args.profile)
        path = integrations.integration_path(root, "caldav", profile)
        if not path:
            raise ValueError
    except (result.MechanicError, ValueError):
        raise ConnectorError("profile-unresolved", fix="Select a configured CalDAV profile with --profile.") from None
    config = integrations.validate_integration(path)
    channels = config.get("channels")
    ref = f"keychain:gilberto/caldav/{profile}"
    if (config.get("provider") != "caldav" or config.get("profile") != profile
            or config.get("secret") != ref or not isinstance(channels, list)
            or len(channels) != 1 or not isinstance(channels[0], str)):
        raise ConnectorError("provider", fix="Check the profile, keychain reference and single calendar URL.")
    if args.url is not None and args.url != channels[0]:
        raise ConnectorError("provider", fix="Use the calendar URL configured for this profile.")
    return f"caldav:{profile}", channels[0], ref


def _run(argv, env):
    parser = result.ArgParser(prog="utility-caldav-read", allow_abbrev=False)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--date")
    parser.add_argument("--timezone", default=env.get("TZ") or "UTC")
    parser.add_argument("--target", default="journey")
    parser.add_argument("--profile")
    parser.add_argument("--url")
    try:
        from occurrences import normalize

        args = parser.parse_args(argv)
        zone = ZoneInfo(args.timezone)
        day = date.fromisoformat(args.date) if args.date is not None else datetime.now(zone).date()
        start = datetime.combine(day, time.min, zone)
        root = vault_io.vault_root(env)
        source, url, ref = _configuration(root, args)
        resources = read_calendar(url, ref, start, start + timedelta(days=1))
        items = normalize(resources, day, zone, url, source)
        if args.refresh:
            agenda = runpy.run_path(str(CORE / "gilberto-capability-journey-agenda/script.py"))
            agenda["reconcile"](root, day, url, source, items)
        return items
    except ConnectorError:
        raise
    except ImportError:
        raise ConnectorError("provider", fix="Install icalendar and recurring-ical-events.") from None
    except (result.MechanicError, OSError, ValueError, LookupError, OverflowError):
        raise ConnectorError("provider", fix="Check the date, IANA time zone, vault and integration settings.") from None


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
