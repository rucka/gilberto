import http.client
import io
import ipaddress
import json
import os
import socket
import ssl
import sys
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    import feedparser
    from _lib import connector, frontmatter, result
    from _lib.connector import ConnectorError
    from _lib.url_validate import validate_url
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "install feedparser and set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

LIMIT = 10_000_000


def _connect(url):
    try:
        feed = urlsplit(validate_url(url))
    except result.MechanicError:
        raise ConnectorError("provider", reason="invalid feed URL")
    if (feed.scheme != "https" or feed.port not in (None, 443) or feed.path != "/feed"
            or feed.query or feed.fragment):
        raise ConnectorError("provider", reason="expected public HTTPS /feed URL")

    host = feed.hostname
    addresses = [ipaddress.ip_address(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    if not addresses or any(
        not ip.is_global or ip.is_multicast or ip.is_reserved
        or (isinstance(ip, ipaddress.IPv6Address) and ip.is_site_local)
        for ip in addresses
    ):
        raise ConnectorError("provider", reason="non-public destination")

    # Pin the checked IP, keeping the publication hostname for TLS and Host.
    context = ssl.create_default_context()
    conn = http.client.HTTPSConnection(host, context=context, timeout=15)
    sock = socket.create_connection((str(addresses[0]), 443), timeout=15)
    conn.sock = context.wrap_socket(sock, server_hostname=host)
    return conn


def _download(url):
    for _ in range(6):
        conn = _connect(url)
        try:
            conn.request("GET", "/feed", headers={"User-Agent": "gilberto-utility-substack-read"})
            with conn.getresponse() as response:
                status = response.status
                if status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                    url = urljoin(url, response.getheader("Location"))
                    continue
                if status in (404, 410):
                    raise ConnectorError("not-found", status=status)
                if status == 429:
                    raise ConnectorError("rate-limit", status=status)
                if status == 408 or status >= 500:
                    raise OSError("feed unavailable")
                if status != 200:
                    raise ConnectorError("provider", status=status)
                size = response.length
                raw = response.read(LIMIT + 1)
                if len(raw) > LIMIT:
                    raise ConnectorError("provider", reason="feed too large")
                if size is not None and size != len(raw):
                    raise OSError("incomplete feed")
                return raw
        except http.client.HTTPException as exc:
            raise OSError("invalid HTTP response") from exc
        finally:
            conn.close()
    raise ConnectorError("provider", reason="too many redirects")


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.row_has_cells = False

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")
        elif tag in ("td", "th"):
            # Cell and row end tags can be omitted.
            if self.row_has_cells:
                self.parts.append("\t")
            self.row_has_cells = True
        elif tag == "tr":
            self.handle_endtag("tr")

    def handle_endtag(self, tag):
        if tag in ("tr", "table") and self.row_has_cells:
            self.row_has_cells = False
            self.parts.append("\n")
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n")


def _visible_text(html):
    text = _Text()
    text.feed(html)
    text.close()
    return "".join(text.parts).strip()


class _RSS(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ConnectorError("provider", reason="RSS document types are unsupported")


def _items(raw, profile):
    # Require a complete RSS channel before accepting feedparser's tolerant output.
    root = ET.fromstring(raw, parser=ET.XMLParser(target=_RSS()))
    if root.tag != "rss" or root.find("channel") is None:
        raise ConnectorError("provider", reason="expected RSS channel")
    parsed = feedparser.parse(io.BytesIO(raw))
    if parsed.bozo:
        raise ConnectorError("provider", reason="malformed feed")
    items = []
    for item, entry in zip(root.findall("channel/item"), parsed.entries, strict=True):
        # feedparser can synthesize a link from GUID, which needn't be a permalink.
        try:
            link = validate_url(item.findtext("link", "").strip())
        except result.MechanicError:
            continue
        key = item.findtext("guid", "").strip() or link
        published = entry.get("published_parsed")
        if not published:
            raise ConnectorError("provider", reason="missing or invalid publication date")
        created = time.strftime("%Y-%m-%d", published)
        content = (entry.get("content") or [{}])[0].get("value", "")
        body = _visible_text(content) or _visible_text(entry.get("summary", ""))
        md = frontmatter.dump({"title": entry.get("title") or link}, body + "\n")
        items.append({"id": key, "markdown": connector.normalize_item(md, link, profile, created=created)})
    return items


def _run(argv, env):
    parser = result.ArgParser(prog="utility-substack-read")
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="expected --url and --profile")
    if not args.profile:
        raise ConnectorError("profile-unresolved")
    profile = f"substack:{args.profile}"
    connector.normalize_item("", args.url, profile)
    try:
        raw = connector.retry(lambda: _download(args.url))
        return _items(raw, profile)
    except (OSError, ValueError, LookupError, ET.ParseError):
        raise ConnectorError("provider", reason="could not read RSS feed")


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
