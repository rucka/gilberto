"""Internxt backup transport `put|get|exists|list` over the CLI's local WebDAV (127.0.0.1, pinned certificate).
No credentials are stored by Gilberto: the Internxt CLI session (`internxt login`, `internxt webdav enable`) is the only secret."""
import contextlib
import hashlib
import http.client
import json
import os
import ssl
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import backup, backup_http
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

DAV = "{DAV:}"
LIMIT = 4 * 1024 * 1024 * 1024
# The CLI WebDAV rejects zero-byte PUT (HTTP 400): the empty-content object is stored as this nonempty versioned marker, at that exact key only.
EMPTY_KEY_NAME = "objects/" + hashlib.sha256(b"").hexdigest()
EMPTY_MARKER = b"gilberto-internxt-empty-object/v1\n"


def _is_empty_key(key):
    parts = backup.safe_rel(key).split("/")
    return len(parts) == 3 and "/".join(parts[1:]) == EMPTY_KEY_NAME


class InternxtTransport:
    verification_scope = "remote"
    backup_parallelism = 6

    def __init__(self, profile, env, sleep=time.sleep, folder=None):
        if profile != "default":
            raise ConnectorError("profile-unresolved", reason="use default for the active Internxt account")
        self.sleep = sleep
        self.root = "/" + backup.folder_name(folder)
        try:
            self.port = int(env.get("GILBERTO_INTERNXT_PORT", "3005"))
            if not 1 <= self.port <= 65535:
                raise ValueError
        except ValueError:
            raise ConnectorError("provider", reason="invalid WebDAV port") from None
        try:
            home = env.get("HOME") or env.get("USERPROFILE") or os.path.expanduser("~")
            self.cert = (Path(home) / ".internxt-cli/certs/cert.crt").read_text(encoding="ascii")
        except (OSError, UnicodeError):
            raise ConnectorError("auth", reason="run internxt login and internxt webdav enable") from None
        self._made = set()
        self._mkdir_lock = threading.Lock()
        self._repair_active = False

    @property
    def repair_endpoint_identity(self):
        return f"127.0.0.1:{self.port}:{backup.sha256(self.cert.encode('ascii'))}"

    def _once(self, method, path, body=None, headers=None):
        # The CLI certificate names the host as a DNS name: verify the chain against that certificate only, then require an exact peer match.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.load_verify_locations(cadata=self.cert)
        conn = http.client.HTTPSConnection("127.0.0.1", self.port, context=context, timeout=60)
        try:
            conn.connect()
            if conn.sock.getpeercert(binary_form=True) != ssl.PEM_cert_to_DER_cert(self.cert):
                raise ConnectorError("auth", reason="unexpected Internxt WebDAV certificate")
            conn.request(method, urllib.parse.quote(path), body=body, headers=headers or {})
            r = conn.getresponse()
            data = r.read()
            return r.status, data
        except ssl.SSLError:
            raise ConnectorError("auth", reason="check the local Internxt WebDAV certificate") from None
        except http.client.HTTPException as e:
            raise OSError("WebDAV connection failed") from e
        finally:
            conn.close()

    def _call(self, method, path, body=None, headers=None, ok=(200, 201, 204), allow=()):
        def go():
            status, data = self._once(method, path, body, headers)
            if status in ok or status in allow:
                return status, data
            backup_http.check(status, "check internxt webdav status")

        if self._repair_active:
            try:
                return go()
            except OSError:
                raise ConnectorError("provider", reason="repair request failed; stop and recheck before retry") from None
        return backup_http.with_retry(go, self.sleep)

    @contextlib.contextmanager
    def repair_session(self):
        """Rate-limited repair cannot safely retry any provider request."""
        previous = self._repair_active
        self._repair_active = True
        try:
            yield
        finally:
            self._repair_active = previous

    def _path(self, key):
        return f"{self.root}/{backup.safe_rel(key)}"

    def _mkcols(self, key):
        parts = backup.safe_rel(key).split("/")[:-1]
        with self._mkdir_lock:
            for path in [self.root, *(f"{self.root}/{'/'.join(parts[:i + 1])}" for i in range(len(parts)))]:
                if path not in self._made:
                    self._call("MKCOL", path, ok=(201,), allow=(405,))  # 405: already exists
                    self._made.add(path)

    def put(self, key, data):
        if len(data) > LIMIT:
            raise ConnectorError("provider", reason="object too large for WebDAV")
        if not data and _is_empty_key(key):
            data = EMPTY_MARKER
        self._mkcols(key)
        self._call("PUT", self._path(key), data, {"Content-Type": "application/octet-stream"})

    def verify_object_write(self, key, digest):
        """Allow bounded visibility delay after a successful ordinary backup PUT."""
        for delay in (0, 0.5, 2, 5):
            if delay:
                self.sleep(delay)
            try:
                return backup.sha256(self.get(key)) == digest
            except ConnectorError as error:
                if error.code != "not-found":
                    raise
        return False

    def put_missing(self, key, data):
        """One repair write attempt. Never replay an ambiguous write or 429.
        The caller just verified absence and excludes concurrent writers. The
        server may not enforce If-None-Match, so this is not a CAS guarantee."""
        parts = backup.safe_rel(key).split("/")
        if len(parts) != 3 or parts[1] != "objects" or parts[2] != backup.sha256(data):
            raise ConnectorError("provider", reason="repair requires a content-addressed object matching its key")
        if len(data) > LIMIT:
            raise ConnectorError("provider", reason="object too large for WebDAV")
        payload = EMPTY_MARKER if not data and _is_empty_key(key) else data
        self._mkcols(key)
        try:
            status, _ = self._once("PUT", self._path(key), payload,
                                   {"Content-Type": "application/octet-stream", "If-None-Match": "*"})
            if status in (200, 204, 409, 412):
                raise ConnectorError("provider", reason="repair did not report a new object; recheck inventory without retry")
            if status != 201:
                backup_http.check(status, "check internxt webdav status")
        except OSError:
            raise ConnectorError("provider", reason="repair write outcome uncertain; recheck inventory before retry") from None

    def get(self, key):
        try:
            data = self._call("GET", self._path(key), ok=(200,))[1]
            return b"" if data == EMPTY_MARKER and _is_empty_key(key) else data
        except ConnectorError as e:
            if e.code == "not-found":
                raise ConnectorError("not-found", key=key) from None
            raise

    def exists(self, key):
        status, _ = self._call("PROPFIND", self._path(key), b"", {"Depth": "0"}, ok=(207,), allow=(404,))
        return status == 207

    def _children(self, path):
        status, body = self._call("PROPFIND", path, b"", {"Depth": "1"}, ok=(207,), allow=(404,))
        if status == 404:
            return None
        if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
            raise ConnectorError("provider", reason="unexpected WebDAV response")
        try:
            tree = ET.fromstring(body)
        except ET.ParseError:
            raise ConnectorError("provider", reason="unexpected WebDAV response") from None
        out = []
        for r in tree.iter(f"{DAV}response"):
            href = urllib.parse.unquote(urllib.parse.urlparse(r.findtext(f"{DAV}href", "")).path).rstrip("/")
            if href and href != path:
                out.append((href, r.find(f".//{DAV}resourcetype/{DAV}collection") is not None))
        return out

    def list(self, prefix):
        top = f"{self.root}/{backup.safe_rel(prefix.rstrip('/'))}" if prefix.rstrip("/") else self.root
        keys, todo = [], [top]
        while todo:
            kids = self._children(todo.pop())
            for href, is_dir in kids or ():
                (todo if is_dir else keys).append(href)
        return sorted(k[len(self.root) + 1:] for k in keys)


def make(profile, env, folder=None):
    return InternxtTransport(profile, env, folder=folder)
