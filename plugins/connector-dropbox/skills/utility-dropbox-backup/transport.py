"""Dropbox backup transport `put|get|exists|list` over the HTTP API, inside the app folder (scopes files.content.read/write, files.metadata.read).
The refresh token lives in the keychain profile `<profile>-backup`; access tokens stay in memory."""
import json
import hashlib
import os
import sys
import time
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import backup, backup_http, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

ORIGIN = "https://api.dropboxapi.com"
CONTENT = "https://content.dropboxapi.com"
CHUNK = 64 * 1024 * 1024


def _json(body):
    try:
        return json.loads(body)
    except (ValueError, TypeError):
        return {}


def _not_found(body):
    err = _json(body).get("error")
    return isinstance(err, dict) and isinstance(err.get("path"), dict) and err["path"].get(".tag") == "not_found"


class DropboxTransport:
    verification_scope = "remote"

    def __init__(self, profile, env, sleep=time.sleep, folder=None):
        self.sleep = sleep
        self.root = "/" + backup.folder_name(folder)
        origin = backup_http.base_url("", env, "GILBERTO_DROPBOX_URL")
        self.api, self.content = (origin or ORIGIN), (origin or CONTENT)
        try:
            secret = json.loads(secrets.get("dropbox", f"{profile}-backup"))
            self.app_key, self.refresh = secret["app_key"], secret["refresh_token"]
            if not all(isinstance(v, str) and v for v in (self.app_key, self.refresh)):
                raise ValueError
        except (ConnectorError, OSError, TypeError, KeyError, ValueError):
            raise ConnectorError("auth", reason="register the Dropbox backup profile (app_key + refresh_token)") from None
        self.app_secret = secret.get("app_secret")
        self._access = None

    def _token(self):
        if not self._access:
            fields = {"grant_type": "refresh_token", "refresh_token": self.refresh, "client_id": self.app_key}
            if self.app_secret:
                fields["client_secret"] = self.app_secret
            r = backup_http.with_retry(lambda: self._once("POST", f"{self.api}/oauth2/token", {"Content-Type": "application/x-www-form-urlencoded"}, backup_http.form(fields)), self.sleep)
            if r.status in (400, 401):
                raise ConnectorError("auth", reason="Dropbox refused the refresh token; authorize the backup profile again")
            self._access = _json(r.body).get("access_token")
            if not self._access:
                raise ConnectorError("provider", reason="Dropbox returned no access token")
        return self._access

    @staticmethod
    def _once(method, url, headers, data):
        r = backup_http.request(method, url, headers, data)
        if r.status == 429 or r.status == 408 or r.status >= 500:
            backup_http.check(r.status)
        return r

    def _call(self, url, arg=None, data=b"", json_body=None, allow=()):
        """POST with bearer auth (one refresh on 401). -> Response for 200 or a status in `allow`."""
        headers = {"Content-Type": "application/octet-stream" if arg is not None else "application/json"}
        if arg is not None:
            headers["Dropbox-API-Arg"] = json.dumps(arg)
        body = data if arg is not None else json.dumps(json_body).encode()
        for attempt in (0, 1):
            h = {**headers, "Authorization": f"Bearer {self._token()}"}
            r = backup_http.with_retry(lambda: self._once("POST", url, h, body), self.sleep)
            if r.status == 401 and attempt == 0:
                self._access = None
                continue
            if r.status == 200 or r.status in allow:
                return r
            backup_http.check(r.status)

    def _path(self, key):
        return f"{self.root}/{backup.safe_rel(key)}"

    def put(self, key, data):
        path = self._path(key)
        commit = {"path": path, "mode": "overwrite", "mute": True}
        if len(data) <= CHUNK:
            self._call(f"{self.content}/2/files/upload", commit, data)
            return
        first = self._call(f"{self.content}/2/files/upload_session/start", {"close": False}, data[:CHUNK])
        sid, offset = _json(first.body)["session_id"], min(CHUNK, len(data))
        while len(data) - offset > CHUNK:
            self._call(f"{self.content}/2/files/upload_session/append_v2", {"cursor": {"session_id": sid, "offset": offset}, "close": False}, data[offset:offset + CHUNK])
            offset += CHUNK
        self._call(f"{self.content}/2/files/upload_session/finish", {"cursor": {"session_id": sid, "offset": offset}, "commit": commit}, data[offset:])

    def get(self, key):
        r = self._call(f"{self.content}/2/files/download", {"path": self._path(key)}, allow=(409,))
        if r.status == 409:
            if _not_found(r.body):
                raise ConnectorError("not-found", key=key)
            raise ConnectorError("provider", reason="Dropbox could not read the object")
        return r.body

    def exists(self, key):
        r = self._call(f"{self.api}/2/files/get_metadata", json_body={"path": self._path(key)}, allow=(409,))
        if r.status == 409:
            if _not_found(r.body):
                return False
            raise ConnectorError("provider", reason="Dropbox could not read the object")
        return _json(r.body).get(".tag") == "file"

    def matches(self, key, data, digest):
        r = self._call(f"{self.api}/2/files/get_metadata", json_body={"path": self._path(key)}, allow=(409,))
        if r.status == 409:
            if _not_found(r.body):
                return False
            raise ConnectorError("provider", reason="Dropbox could not read the object")
        metadata = _json(r.body)
        remote = metadata.get("content_hash")
        if metadata.get(".tag") != "file" or not isinstance(remote, str):
            return None
        hashes = b"".join(hashlib.sha256(data[i:i + 4194304]).digest() for i in range(0, len(data), 4194304))
        return remote == hashlib.sha256(hashes).hexdigest()

    def list(self, prefix):
        folder = f"{self.root}/{backup.safe_rel(prefix.rstrip('/'))}" if prefix.rstrip("/") else self.root
        r = self._call(f"{self.api}/2/files/list_folder", json_body={"path": folder, "recursive": True, "limit": 2000}, allow=(409,))
        if r.status == 409:
            if _not_found(r.body):
                return []
            raise ConnectorError("provider", reason="Dropbox could not list the folder")
        keys = []
        while True:
            page = _json(r.body)
            keys += [e["path_display"][len(self.root) + 1:] for e in page.get("entries", []) if e.get(".tag") == "file"]
            if not page.get("has_more"):
                return sorted(keys)
            r = self._call(f"{self.api}/2/files/list_folder/continue", json_body={"cursor": page["cursor"]})


def make(profile, env, folder=None):
    return DropboxTransport(profile, env, folder=folder)
