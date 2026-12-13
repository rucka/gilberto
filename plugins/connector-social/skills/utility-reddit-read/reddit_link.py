import re
from urllib.parse import urlsplit

from _lib.connector import ConnectorError

_HOSTS = ("reddit.com", "www.reddit.com", "old.reddit.com", "new.reddit.com")
_ID = r"[a-z0-9]{1,10}"
_THREAD = re.compile(rf"/r/([A-Za-z0-9_]{{2,21}})/comments/({_ID})(?:/[^/\s]*)?/?")
_SHORT = re.compile(rf"/({_ID})")


def parse(url):
    """Supported Reddit thread link -> (lowercase community or None for redd.it, thread id); else `provider`."""
    bad = ConnectorError("provider", reason="Use a reddit.com thread link (/r/<community>/comments/<id>) or redd.it/<id>")
    if not isinstance(url, str) or not url.isprintable() or url != url.strip():
        raise bad
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise bad from None
    if parts.scheme != "https" or "@" in parts.netloc or port is not None or not host:
        raise bad
    if host == "redd.it":
        match = _SHORT.fullmatch(parts.path)
        return (None, match[1]) if match else _raise(bad)
    match = host in _HOSTS and _THREAD.fullmatch(parts.path)
    return (match[1].lower(), match[2]) if match else _raise(bad)


def _raise(error):
    raise error
