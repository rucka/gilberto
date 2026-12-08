import json
import re
import uuid

from _lib.connector import ConnectorError
from _lib.result import MechanicError

from . import net, page as _page, proc

PIN = "0.45.0"  # exact pin, mirrored in plugins/connector-browser/npm-requirements.txt
BIN = "agent-browser"
VERSION_TIMEOUT = 10
OPEN_TIMEOUT, READ_TIMEOUT, CLOSE_TIMEOUT = 45, 30, 10  # 85s worst case, under the 120s capability-fetch kill


def _call(session, argv, timeout):
    code, out, err = proc.run([BIN, "--session", session, "--json", *argv], timeout)
    try:
        res = json.loads(out)
    except ValueError:
        raise ConnectorError("provider", reason=(err or out).strip()[:200] or "agent-browser returned unreadable output")
    if code or not isinstance(res, dict) or not res.get("success"):
        raise _page.failure(res.get("error") if isinstance(res, dict) and res.get("error") else err)
    return res.get("data") or {}


def _close(session):
    try:
        proc.run([BIN, "--session", session, "close"], CLOSE_TIMEOUT)
    except (ConnectorError, MechanicError):
        pass


def smoke():
    """Real call on a local data: page (no network): proves the installed CLI launches a browser and reads it."""
    session = f"gilberto-browse-{uuid.uuid4().hex[:12]}"
    try:
        _call(session, ["open", "data:text/html,<title>ok</title><h1>gilberto-smoke</h1>"], OPEN_TIMEOUT)
        if "gilberto-smoke" not in str(_call(session, ["read"], READ_TIMEOUT).get("content")):
            raise ConnectorError("provider", reason="smoke-failed")
    finally:
        _close(session)


def version():
    """Installed CLI version string (`0.45.0`), else None."""
    try:
        code, out, _ = proc.run([BIN, "--version"], VERSION_TIMEOUT)
    except ConnectorError:
        return None
    m = re.search(r"\d+\.\d+\.\d+", out) if code == 0 else None
    return m.group(0) if m else None


def fetch(url, env):
    """Render in an isolated, always-closed session -> (title, markdown). Wall -> provider `blocked`; empty -> NO_CONTENT."""
    net.check_public(url)
    session = f"gilberto-browse-{uuid.uuid4().hex[:12]}"
    try:
        opened = _call(session, ["open", url], OPEN_TIMEOUT)
        page = _call(session, ["read"], READ_TIMEOUT)
    finally:
        _close(session)
    net.check_public(page.get("finalUrl") or opened.get("url") or url)
    return _page.finish(url, opened.get("title"), page.get("content"))
