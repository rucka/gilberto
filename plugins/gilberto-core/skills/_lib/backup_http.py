"""Shared plumbing for provider backup transports: HTTPS without redirects, typed errors, retry. Tokens never reach errors or logs."""
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import connector
from .connector import ConnectorError

_LOOPBACK = re.compile(r"http://127\.0\.0\.1:\d{1,5}")


class Response:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def base_url(default, env, var):
    """Provider API origin; only a loopback http origin may override it (fake provider servers in tests)."""
    override = env.get(var)
    if override:
        if not _LOOPBACK.fullmatch(override):
            raise ConnectorError("provider", reason=f"{var} must be http://127.0.0.1:<port>")
        return override
    return default


def request(method, url, headers=None, data=None, timeout=30):
    """-> Response for any HTTP status; OSError on network failure (retryable)."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return Response(r.status, r.headers, r.read())
    except urllib.error.HTTPError as e:
        try:
            return Response(e.code, e.headers, e.read())
        finally:
            e.close()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise OSError("provider unreachable") from e


def check(status, hint="check the account and retry"):
    """Map a non-success status to the connector error codes (5xx/408 raise OSError so `retry` backs off)."""
    if status in (401, 403):
        raise ConnectorError("auth", reason="provider refused the credentials; authorize the backup profile again")
    if status == 404:
        raise ConnectorError("not-found")
    if status == 429:
        raise ConnectorError("rate-limit", reason="try again later")
    if status == 408 or status >= 500:
        raise OSError(f"provider unavailable ({status})")
    raise ConnectorError("provider", reason=f"unexpected status {status}: {hint}")


def with_retry(fn, sleep=time.sleep):
    """Retry rate-limit and transient failures; surface exhausted network errors as a typed `provider` error."""
    try:
        return connector.retry(fn, sleep=sleep)
    except OSError:
        raise ConnectorError("provider", reason="provider unreachable, check connectivity and retry") from None


def form(fields):
    return urllib.parse.urlencode(fields).encode()
