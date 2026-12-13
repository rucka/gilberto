import http.client
import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from _lib.connector import ConnectorError
from _lib.url_validate import validate_url

from . import net, page

ENDPOINT = "http://127.0.0.1:9200/mcp"  # BrowserOS's local MCP server; override with $BROWSEROS_MCP_URL (loopback only)
TIMEOUT = 30  # per request
BUDGET = 90  # whole adapter, under the 120s capability-fetch kill
PROTOCOL = "2025-03-26"
_clock = time.monotonic
_NAV = re.compile(r"navigate|goto|open[_-]?(url|page|tab)?$", re.I)
_CONTENT = (re.compile(r"markdown", re.I), re.compile(r"content", re.I), re.compile(r"text", re.I), re.compile(r"read|snapshot", re.I))
_LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _unavailable(detail):
    return ConnectorError("provider", reason="browseros-unavailable", detail=str(detail)[:200])


def endpoint(env):
    url = (env.get("BROWSEROS_MCP_URL") or ENDPOINT).strip()
    try:
        validate_url(url)
    except Exception as e:
        raise ConnectorError("provider", reason="browseros-bad-endpoint", detail=str(e)[:200])
    if urlsplit(url).hostname not in _LOOPBACK:
        raise ConnectorError("provider", reason="browseros-endpoint-not-loopback")
    return url


def _post(url, payload, headers, timeout):
    """-> (response headers, decoded JSON-RPC message or None); the one network call (tests run a real stub server)."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, ctype, hdrs = r.read(5_000_000).decode("utf-8", "replace"), r.headers.get("Content-Type", ""), dict(r.headers)
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        raise _unavailable(e)
    if not raw.strip():
        return hdrs, None
    if "text/event-stream" in ctype:
        datas = [l[5:].strip() for l in raw.splitlines() if l.startswith("data:")]
        raw = datas[-1] if datas else ""
    try:
        return hdrs, json.loads(raw)
    except ValueError:
        raise ConnectorError("provider", reason="browseros-bad-response")


class Client:
    def __init__(self, url, deadline):
        self.url, self.deadline, self.sid, self.n, self.info = url, deadline, None, 0, {}

    def _timeout(self):
        left = self.deadline - _clock()
        if left <= 0:
            raise ConnectorError("provider", reason="timeout", command="browseros")
        return min(TIMEOUT, left)

    def _headers(self):
        return {"Mcp-Session-Id": self.sid} if self.sid else {}

    def notify(self, method):
        _post(self.url, {"jsonrpc": "2.0", "method": method}, self._headers(), self._timeout())

    def call(self, method, params=None):
        self.n += 1
        hdrs, msg = _post(self.url, {"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}, self._headers(), self._timeout())
        sid = next((v for k, v in hdrs.items() if k.lower() == "mcp-session-id"), None)
        self.sid = sid or self.sid
        if not isinstance(msg, dict) or msg.get("id") != self.n:
            raise ConnectorError("provider", reason="browseros-bad-response")
        if msg.get("error"):
            raise page.failure(f"browseros {method}: {(msg['error'] or {}).get('message', msg['error'])}")
        return msg.get("result") or {}


def _arg(tool, preferred):
    props = ((tool.get("inputSchema") or {}).get("properties") or {})
    return next((k for k in props if k.lower() in preferred), None)


def discover(tools):
    """tools/list -> (navigate tool, url arg, content tool); names are never hard-coded. Missing -> provider `browseros-tool-missing`."""
    tools = [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
    nav = next((t for t in tools if _NAV.search(t["name"]) and _arg(t, ("url", "uri", "href"))), None)
    content = next((t for rx in _CONTENT for t in tools if rx.search(t["name"]) and t is not nav), None)
    if not nav or not content:
        raise ConnectorError("provider", reason="browseros-tool-missing", missing=[n for n, t in (("navigate", nav), ("content", content)) if not t])
    return nav, _arg(nav, ("url", "uri", "href")), content


def connect(env):
    """-> (client, navigate tool, url arg, content tool): initialize + discovery; unreachable -> `browseros-unavailable`."""
    client = Client(endpoint(env), _clock() + BUDGET)
    init = client.call("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "gilberto-utility-browse", "version": "0"}})
    client.info = init.get("serverInfo") if isinstance(init.get("serverInfo"), dict) else {}
    client.notify("notifications/initialized")
    nav, arg, content = discover(client.call("tools/list").get("tools") or [])
    return client, nav, arg, content


def _text(result):
    out = "\n".join(str(c.get("text") or "") for c in result.get("content") or [] if isinstance(c, dict) and c.get("type") == "text")
    if result.get("isError"):
        raise page.failure(out or "browseros tool failed")
    return out


def _reported_urls(result):
    """Absolute URLs the tool reports (structuredContent or a JSON text part: url|finalUrl|currentUrl)."""
    objs = [result.get("structuredContent")]
    for c in result.get("content") or []:
        if isinstance(c, dict) and c.get("type") == "text":
            try:
                objs.append(json.loads(c.get("text") or ""))
            except ValueError:
                pass
    return [
        v.strip()
        for o in objs
        if isinstance(o, dict)
        for k, v in o.items()
        if k.lower() in ("url", "finalurl", "currenturl") and isinstance(v, str) and urlsplit(v.strip()).scheme
    ]


def _navigated(result):
    """Navigate result -> text, after rechecking every URL it reports (redirects); never the page content. Unreported -> not checkable (SKILL.md)."""
    out = _text(result)
    for final in _reported_urls(result):
        net.check_public(final)
    return out


def fetch(url, env):
    """Authenticated browsing through the user's BrowserOS over MCP (no credentials handled here) -> (title, markdown)."""
    net.check_public(url)
    client, nav, arg, content = connect(env)
    _navigated(client.call("tools/call", {"name": nav["name"], "arguments": {arg: url}}))
    body = _text(client.call("tools/call", {"name": content["name"], "arguments": {}}))
    m = re.match(r"\s*#\s+(.+)", body)
    return page.finish(url, m.group(1) if m else "", body)
