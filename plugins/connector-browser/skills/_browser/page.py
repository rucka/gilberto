import re

from _lib.connector import ConnectorError
from _lib.result import MechanicError

_WALL = re.compile(r"just a moment|attention required|access denied|verify you are (a )?human|are you a robot|captcha|checking your browser|unusual traffic", re.I)
WALL_MAX = 2000  # a long page that merely mentions a captcha is content, not a wall


def failure(error):
    """Backend error text -> ConnectorError (auth = HTTP 401/403)."""
    s = str(error)[:300]
    if re.search(r"\b40[13]\b", s):
        return ConnectorError("auth", reason=s)
    if re.search(r"\b(404|410)\b|ERR_NAME_NOT_RESOLVED", s):
        return ConnectorError("not-found", reason=s)
    if re.search(r"\b429\b", s):
        return ConnectorError("rate-limit", reason=s)
    return ConnectorError("provider", reason=s or "backend failed")


def finish(url, title, content):
    """Rendered page -> (title, markdown). Bot wall -> provider `blocked` (never escalated); empty -> NO_CONTENT."""
    title, content = str(title or "").strip(), str(content or "").strip()
    if len(content) < WALL_MAX and _WALL.search(f"{title}\n{content}"):
        raise ConnectorError("provider", reason="blocked")
    if not content:
        raise MechanicError("NO_CONTENT", url=url)
    return title, content + "\n"
