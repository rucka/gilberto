import http.client
import time

from _lib.connector import ConnectorError

ATTEMPTS, TIMEOUT, MAX_BYTES = 3, 10, 1_000_000
_sleep = time.sleep


def call(host, method, path, headers, body=None):
    """One HTTPS exchange -> (status, bytes). No redirects followed; 429, 5xx and network errors retried (bounded) then typed."""
    for attempt in range(ATTEMPTS):
        last = attempt == ATTEMPTS - 1
        try:
            conn = http.client.HTTPSConnection(host, timeout=TIMEOUT)
            try:
                conn.request(method, path, body, headers)
                response = conn.getresponse()
                status, data = response.status, response.read(MAX_BYTES + 1)
            finally:
                conn.close()
        except (OSError, http.client.HTTPException):
            if last:
                raise ConnectorError("provider", reason="Reddit is unreachable, retry later") from None
        else:
            if len(data) > MAX_BYTES:
                raise ConnectorError("provider", reason="Reddit response too large")
            if status == 429 and last:
                raise ConnectorError("rate-limit", reason="Reddit rate limit reached, retry later")
            if status < 500 and status != 429:
                return status, data
            if last:
                raise ConnectorError("provider", reason="Reddit is unavailable, retry later")
        _sleep(0.5 * 2**attempt)
