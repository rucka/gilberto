import json
import re
import uuid

from _lib.connector import ConnectorError
from _lib.result import MechanicError

from . import net, proc

PIN = "0.45.0"  # exact pin, mirrored in plugins/connector-browser/npm-requirements.txt
BIN = "agent-browser"
OPEN_TIMEOUT, READ_TIMEOUT, CLOSE_TIMEOUT = 45, 30, 10  # 85s worst case, under the 120s capability-fetch kill
_WALL = re.compile(r"just a moment|attention required|access denied|verify you are (a )?human|are you a robot|captcha|checking your browser|unusual traffic", re.I)
WALL_MAX = 2000  # a long page that merely mentions a captcha is content, not a wall


def _failure(error):
    s = str(error)[:300]
    if re.search(r"\b40[13]\b", s):
        return ConnectorError("auth", reason=s)
    if re.search(r"\b(404|410)\b|ERR_NAME_NOT_RESOLVED", s):
        return ConnectorError("not-found", reason=s)
    if re.search(r"\b429\b", s):
        return ConnectorError("rate-limit", reason=s)
    return ConnectorError("provider", reason=s or "agent-browser failed")


def _call(session, argv, timeout):
    code, out, err = proc.run([BIN, "--session", session, "--json", *argv], timeout)
    try:
        res = json.loads(out)
    except ValueError:
        raise ConnectorError("provider", reason=(err or out).strip()[:200] or "agent-browser returned unreadable output")
    if code or not isinstance(res, dict) or not res.get("success"):
        raise _failure(res.get("error") if isinstance(res, dict) and res.get("error") else err)
    return res.get("data") or {}


def _close(session):
    try:
        proc.run([BIN, "--session", session, "close"], CLOSE_TIMEOUT)
    except (ConnectorError, MechanicError):
        pass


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
    title = str(opened.get("title") or "").strip()
    content = str(page.get("content") or "").strip()
    if len(content) < WALL_MAX and _WALL.search(f"{title}\n{content}"):
        raise ConnectorError("provider", reason="blocked")
    if not content:
        raise MechanicError("NO_CONTENT", url=url)
    return title, content + "\n"
