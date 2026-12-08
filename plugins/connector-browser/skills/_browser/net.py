import ipaddress
import socket
from urllib.parse import urlsplit

from _lib.connector import ConnectorError
from _lib.result import MechanicError
from _lib.url_validate import validate_url


def _resolve(host):
    return [i[4][0] for i in socket.getaddrinfo(host, None)]


def check_public(url):
    """Syntactic check, then every address the host resolves to must be public (no loopback/private/link-local)."""
    validate_url(url)
    host = urlsplit(url).hostname
    try:
        ips = _resolve(host)
    except UnicodeError as e:
        raise MechanicError("INVALID_URL", input=url, reason=f"invalid host: {e}")
    except OSError as e:
        raise ConnectorError("provider", reason=f"dns: {e}")
    for ip in ips:
        a = ipaddress.ip_address(ip.split("%")[0])
        if not a.is_global or a.is_multicast:
            raise MechanicError("INVALID_URL", input=url, reason=f"non-public address {ip}")
