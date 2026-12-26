"""Google Drive backup transport `put|get|exists|list`, scope `drive.file` only (the app sees just the files it created).
The refresh token lives in the keychain profile `<profile>-backup`; access tokens stay in memory."""
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import backup, backup_http, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER = "application/vnd.google-apps.folder"
_THROTTLE = ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded")


def _json(body):
    try:
        return json.loads(body)
    except (ValueError, TypeError):
        return {}


def _q(name):
    return name.replace("\\", "\\\\").replace("'", "\\'")


class DriveTransport:
    verification_scope = "remote"

    def __init__(self, profile, env, sleep=time.sleep, folder=None):
        self.sleep = sleep
        self.root = backup.folder_name(folder)
        origin = backup_http.base_url("", env, "GILBERTO_GOOGLE_URL")
        self.api = origin or "https://www.googleapis.com"
        self.token_url = f"{origin}/token" if origin else "https://oauth2.googleapis.com/token"
        try:
            info = json.loads(secrets.get("google", f"{profile}-backup"))
            self.creds = {k: info[k] for k in ("client_id", "client_secret", "refresh_token")}
            if info.get("scopes") != [SCOPE] or not all(isinstance(v, str) and v for v in self.creds.values()):
                raise ValueError
        except (ConnectorError, OSError, TypeError, KeyError, ValueError):
            raise ConnectorError("auth", reason=f"register the Google backup profile with only the {SCOPE} scope") from None
        self._access = None
        self._folders = {}

    def _token(self):
        if not self._access:
            fields = {**self.creds, "grant_type": "refresh_token"}
            r = backup_http.with_retry(lambda: self._once("POST", self.token_url, {"Content-Type": "application/x-www-form-urlencoded"}, backup_http.form(fields)), self.sleep)
            if r.status in (400, 401):
                raise ConnectorError("auth", reason="Google refused the refresh token; authorize the backup profile again")
            if r.status != 200:
                backup_http.check(r.status)
            body = _json(r.body)
            # RFC 6749 5.1: an omitted scope means the grant is unchanged; a reported one must be exactly ours.
            granted = body.get("scope", SCOPE)
            if not isinstance(granted, str) or set(granted.split()) != {SCOPE}:
                raise ConnectorError("auth", reason=f"Google granted a scope other than {SCOPE}; authorize the backup profile again")
            self._access = body.get("access_token")
            if not self._access:
                raise ConnectorError("provider", reason="Google returned no access token")
        return self._access

    @staticmethod
    def _once(method, url, headers, data=None):
        r = backup_http.request(method, url, headers, data)
        if r.status == 429 or r.status == 408 or r.status >= 500:
            backup_http.check(r.status)
        if r.status == 403:
            text = r.body.decode("utf-8", "replace")
            if "storageQuotaExceeded" in text:
                raise ConnectorError("provider", reason="Google Drive storage is full; free space and retry")
            if any(t in text for t in _THROTTLE):
                backup_http.check(429)
        return r

    def _call(self, method, url, headers=None, data=None, allow=()):
        for attempt in (0, 1):
            h = {**(headers or {}), "Authorization": f"Bearer {self._token()}"}
            r = backup_http.with_retry(lambda: self._once(method, url, h, data), self.sleep)
            if r.status == 401 and attempt == 0:
                self._access = None
                continue
            if 200 <= r.status < 300 or r.status in allow:
                return r
            backup_http.check(r.status)

    @staticmethod
    def _in(parents):
        return "(" + " or ".join(f"'{p}' in parents" for p in parents) + ")"

    def _find(self, name, parents, folder=None):
        """Ids of every live child named `name` under any of `parents`, oldest first. Same-named folders made by racing clients all count."""
        q = f"name = '{_q(name)}' and {self._in(parents)} and trashed = false"
        if folder is not None:
            q += f" and mimeType {'=' if folder else '!='} '{FOLDER}'"
        r = self._call("GET", f"{self.api}/drive/v3/files?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "pageSize": 100, "orderBy": "createdTime", "spaces": "drive"}))
        return [f["id"] for f in _json(r.body).get("files", [])]

    def _folder(self, parts, create):
        """Drive folder ids (oldest first) for a path under the backup root; None when absent and not `create`."""
        parents, path = ["root"], ()
        for name in (self.root, *parts):
            path += (name,)
            if path not in self._folders:
                ids = self._find(name, parents, True)
                if not ids and create:
                    meta = json.dumps({"name": name, "mimeType": FOLDER, "parents": [parents[0]]}).encode()
                    self._call("POST", f"{self.api}/drive/v3/files?fields=id", {"Content-Type": "application/json"}, meta)
                    ids = self._find(name, parents, True)  # re-read: a racing client's folder joins ours, never hides it
                if not ids:
                    return None
                self._folders[path] = ids
            parents = self._folders[path]
        return parents

    def _split(self, key):
        *dirs, name = backup.safe_rel(key).split("/")
        return dirs, name

    def put(self, key, data):
        dirs, name = self._split(key)
        parents = self._folder(dirs, True)
        found = self._find(name, parents, False)
        fid = found[0] if found else None
        meta = json.dumps({"name": name, "parents": [parents[0]]} if fid is None else {}).encode()
        url = f"{self.api}/upload/drive/v3/files" + ("" if fid is None else f"/{fid}") + "?uploadType=resumable&fields=id"
        start = self._call("POST" if fid is None else "PATCH", url, {"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "application/octet-stream"}, meta)
        session = start.headers.get("Location")
        if not session or not session.startswith(self.api + "/"):
            raise ConnectorError("provider", reason="Google returned no upload session")
        self._call("PUT", session, {"Content-Type": "application/octet-stream"}, data)

    def get(self, key):
        dirs, name = self._split(key)
        parents = self._folder(dirs, False)
        found = parents and self._find(name, parents, False)
        if not found:
            raise ConnectorError("not-found", key=key)
        return self._call("GET", f"{self.api}/drive/v3/files/{found[0]}?alt=media").body

    def exists(self, key):
        dirs, name = self._split(key)
        parents = self._folder(dirs, False)
        return bool(parents and self._find(name, parents, False))

    def matches(self, key, data, digest):
        dirs, name = self._split(key)
        parents = self._folder(dirs, False)
        found = parents and self._find(name, parents, False)
        if not found:
            return False
        metadata = _json(self._call("GET", f"{self.api}/drive/v3/files/{found[0]}?fields=sha256Checksum").body)
        remote = metadata.get("sha256Checksum")
        return remote == digest if isinstance(remote, str) else None

    def _walk(self, folders, prefix, out):
        token = None
        while True:
            params = {"q": f"{self._in(folders)} and trashed = false", "fields": "nextPageToken,files(id,name,mimeType)", "pageSize": 1000}
            if token:
                params["pageToken"] = token
            page = _json(self._call("GET", f"{self.api}/drive/v3/files?" + urllib.parse.urlencode(params)).body)
            for f in page.get("files", []):
                if f["mimeType"] == FOLDER:
                    self._walk([f["id"]], f"{prefix}{f['name']}/", out)
                else:
                    out.append(prefix + f["name"])
            token = page.get("nextPageToken")
            if not token:
                return

    def list(self, prefix):
        parts = backup.safe_rel(prefix.rstrip("/")).split("/") if prefix.rstrip("/") else []
        folders = self._folder(parts, False)
        out = []
        if folders:
            self._walk(folders, "/".join(parts) + "/" if parts else "", out)
        return sorted(set(out))


def make(profile, env, folder=None):
    return DriveTransport(profile, env, folder=folder)
