import socket

import pytest
from mcp_stub import CONTENT, NAV, PAGE, Stub

from _browser import browseros, net
from _lib.connector import ConnectorError
from _lib.result import MechanicError

URL = "https://members.example.com/dashboard"


@pytest.fixture(autouse=True)
def public(monkeypatch):
    monkeypatch.setattr(net, "_resolve", lambda host: ["93.184.216.34"])


def env(stub):
    return {"BROWSEROS_MCP_URL": stub.url}


def test_success_discovers_tools_and_returns_markdown():
    with Stub() as s:
        title, body = browseros.fetch(URL, env(s))
    assert title == "Members Page" and body == PAGE.strip() + "\n"
    assert s.methods == ["initialize", "notifications/initialized", "tools/list", "tools/call", "tools/call"]
    assert s.calls == [("browser_navigate", {"url": URL}), ("browser_get_markdown", {})]


def test_session_id_is_echoed_after_initialize():
    with Stub(session_id="abc") as s:
        browseros.fetch(URL, env(s))
    assert [sid for _, sid in s.requests] == [None, "abc", "abc", "abc", "abc"]


def test_sse_responses_are_parsed():
    with Stub(sse=True) as s:
        assert browseros.fetch(URL, env(s))[0] == "Members Page"


@pytest.mark.parametrize("nav,content", [
    ({"name": "navigate_to", "inputSchema": {"properties": {"uri": {}}}}, {"name": "get_page_content", "inputSchema": {}}),
    ({"name": "open_url", "inputSchema": {"properties": {"url": {}}}}, {"name": "read_text", "inputSchema": {}}),
])
def test_tool_names_are_discovered_not_hard_coded(nav, content):
    results = {nav["name"]: "ok", content["name"]: "# Hi\n\nbody"}
    with Stub(tools=(nav, content), results=results) as s:
        assert browseros.fetch(URL, env(s))[1].endswith("body\n")
    assert s.calls[0][0] == nav["name"] and s.calls[1][0] == content["name"]


@pytest.mark.parametrize("tools,missing", [([CONTENT], ["navigate"]), ([NAV], ["content"]), ([], ["navigate", "content"]), ([{"name": "browser_navigate", "inputSchema": {"properties": {}}}, CONTENT], ["navigate"])])
def test_missing_tool_is_provider_with_no_page_call(tools, missing):
    with Stub(tools=tools) as s:
        with pytest.raises(ConnectorError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == "provider" and e.value.extra["reason"] == "browseros-tool-missing" and e.value.extra["missing"] == missing
    assert s.calls == []


def test_unreachable_is_browseros_unavailable():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    with pytest.raises(ConnectorError) as e:
        browseros.fetch(URL, {"BROWSEROS_MCP_URL": f"http://127.0.0.1:{port}/mcp"})
    assert e.value.code == "provider" and e.value.extra["reason"] == "browseros-unavailable"


def test_http_error_status_is_browseros_unavailable():
    with Stub(http_status=500) as s:
        with pytest.raises(ConnectorError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.extra["reason"] == "browseros-unavailable"


def test_timeout_is_provider(monkeypatch):
    monkeypatch.setattr(browseros, "TIMEOUT", 0.2)
    with Stub(delay=1) as s:
        with pytest.raises(ConnectorError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == "provider" and e.value.extra["reason"] == "browseros-unavailable"


def test_overall_budget_is_enforced(monkeypatch):
    t = iter([0, 0, 1000, 1000, 1000, 1000])
    monkeypatch.setattr(browseros, "_clock", lambda: next(t))
    with Stub() as s:
        with pytest.raises(ConnectorError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.extra["reason"] == "timeout"


def test_budget_and_timeouts_under_120():
    assert browseros.BUDGET < 120


@pytest.mark.parametrize("text,code", [("HTTP 403 forbidden", "auth"), ("page returned 404", "not-found"), ("429 slow down", "rate-limit"), ("tab crashed", "provider")])
def test_tool_errors_map_to_connector_codes(text, code):
    with Stub(results={"browser_navigate": (text, True)}) as s:
        with pytest.raises(ConnectorError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == code


def test_empty_page_is_no_content():
    with Stub(results={"browser_get_markdown": "  "}) as s:
        with pytest.raises(MechanicError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == "NO_CONTENT"


def test_bot_wall_is_blocked():
    with Stub(results={"browser_get_markdown": "# Just a moment...\n\nChecking your browser"}) as s:
        with pytest.raises(ConnectorError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.extra["reason"] == "blocked"


@pytest.mark.parametrize("bad", ["https://example.com/mcp", "http://192.168.1.5:9200/mcp", "http://evil.test/mcp", "ftp://127.0.0.1/mcp"])
def test_endpoint_must_be_loopback_http(bad):
    with pytest.raises(ConnectorError) as e:
        browseros.endpoint({"BROWSEROS_MCP_URL": bad})
    assert e.value.code == "provider"


def test_default_endpoint_is_loopback():
    assert browseros.endpoint({}) == browseros.ENDPOINT


def test_non_public_target_never_contacts_the_server(monkeypatch):
    monkeypatch.setattr(net, "_resolve", lambda host: ["10.0.0.1"])
    with Stub() as s:
        with pytest.raises(MechanicError):
            browseros.fetch("https://intranet.example.com/", env(s))
    assert s.requests == []


def _internal(monkeypatch):
    monkeypatch.setattr(net, "_resolve", lambda host: ["169.254.169.254"] if host == "internal.test" else ["93.184.216.34"])


@pytest.mark.parametrize("key", ["url", "finalUrl", "currentUrl"])
def test_non_public_final_url_is_invalid_url(monkeypatch, key):
    import json

    _internal(monkeypatch)
    reported = json.dumps({key: "http://internal.test/admin", "title": "x"})
    with Stub(results={"browser_navigate": reported}) as s:
        with pytest.raises(MechanicError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == "INVALID_URL"


def test_public_final_url_is_accepted(monkeypatch):
    import json

    _internal(monkeypatch)
    with Stub(results={"browser_navigate": json.dumps({"url": "https://members.example.com/home"})}) as s:
        assert browseros.fetch(URL, env(s))[0] == "Members Page"


def test_every_reported_url_key_is_checked(monkeypatch):
    import json

    _internal(monkeypatch)
    reported = json.dumps({"url": URL, "finalUrl": "http://internal.test/admin"})
    with Stub(results={"browser_navigate": reported}) as s:
        with pytest.raises(MechanicError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == "INVALID_URL"


def test_page_content_is_never_read_as_tool_metadata(monkeypatch):
    import json

    _internal(monkeypatch)
    body = json.dumps({"name": "pkg", "url": "http://internal.test/"})
    with Stub(results={"browser_get_markdown": body}) as s:
        assert "internal.test" in browseros.fetch(URL, env(s))[1]


def test_structured_content_url_is_checked(monkeypatch):
    _internal(monkeypatch)
    with Stub(results={"browser_navigate": {"finalUrl": "http://internal.test/admin"}}) as s:
        with pytest.raises(MechanicError) as e:
            browseros.fetch(URL, env(s))
    assert e.value.code == "INVALID_URL"
