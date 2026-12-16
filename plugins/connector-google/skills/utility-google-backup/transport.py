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
ROOT = "gilberto-backup"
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
    def __init__(self, profile, env, sleep=time.sleep):
        self.sleep = sleep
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
            self._access = _json(r.body).get("access_token")
            if not self._access:
                raise ConnectorError("provider", reason="Google returned no access token")
        return self._access

    @staticmethod
    def _once(method, url, headers, data=None):
        r = backup_http.request(method, url, headers, data)
        if r.status == 429 or r.status == 408 or r.status >= 500:
            backup_http.check(r.status)
        if r.status == 403 and any(t in r.body.decode("utf-8", "replace") for t in _THROTTLE):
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

    def _find(self, name, parent, folder=None):
        q = f"name = '{_q(name)}' and '{parent}' in parents and trashed = false"
        if folder is not None:
            q += f" and mimeType {'=' if folder else '!='} '{FOLDER}'"
        r = self._call("GET", f"{self.api}/drive/v3/files?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "pageSize": 1, "spaces": "drive"}))
        files = _json(r.body).get("files", [])
        return files[0]["id"] if files else None

    def _folder(self, parts, create):
        """Drive folder id for a path under the backup root; None when absent and not `create`."""
        parent, path = "root", ()
        for name in (ROOT, *parts):
            path += (name,)
            if path not in self._folders:
                fid = self._find(name, parent, True)
                if fid is None and create:
                    meta = json.dumps({"name": name, "mimeType": FOLDER, "parents": [parent]}).encode()
                    fid = _json(self._call("POST", f"{self.api}/drive/v3/files?fields=id", {"Content-Type": "application/json"}, meta).body).get("id")
                if fid is None:
                    return None
                self._folders[path] = fid
            parent = self._folders[path]
        return parent

    def _split(self, key):
        *dirs, name = backup.safe_rel(key).split("/")
        return dirs, name

    def put(self, key, data):
        dirs, name = self._split(key)
        parent = self._folder(dirs, True)
        fid = self._find(name, parent, False)
        meta = json.dumps({"name": name, "parents": [parent]} if fid is None else {}).encode()
        url = f"{self.api}/upload/drive/v3/files" + ("" if fid is None else f"/{fid}") + "?uploadType=resumable&fields=id"
        start = self._call("POST" if fid is None else "PATCH", url, {"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "application/octet-stream"}, meta)
        session = start.headers.get("Location")
        if not session or not session.startswith(self.api + "/"):
            raise ConnectorError("provider", reason="Google returned no upload session")
        self._call("PUT", session, {"Content-Type": "application/octet-stream"}, data)

    def get(self, key):
        dirs, name = self._split(key)
        parent = self._folder(dirs, False)
        fid = parent and self._find(name, parent, False)
        if not fid:
            raise ConnectorError("not-found", key=key)
        return self._call("GET", f"{self.api}/drive/v3/files/{fid}?alt=media").body

    def exists(self, key):
        dirs, name = self._split(key)
        parent = self._folder(dirs, False)
        return bool(parent and self._find(name, parent, False))

    def _walk(self, folder, prefix, out):
        token = None
        while True:
            params = {"q": f"'{folder}' in parents and trashed = false", "fields": "nextPageToken,files(id,name,mimeType)", "pageSize": 1000}
            if token:
                params["pageToken"] = token
            page = _json(self._call("GET", f"{self.api}/drive/v3/files?" + urllib.parse.urlencode(params)).body)
            for f in page.get("files", []):
                if f["mimeType"] == FOLDER:
                    self._walk(f["id"], f"{prefix}{f['name']}/", out)
                else:
                    out.append(prefix + f["name"])
            token = page.get("nextPageToken")
            if not token:
                return

    def list(self, prefix):
        parts = backup.safe_rel(prefix.rstrip("/")).split("/") if prefix.rstrip("/") else []
        folder = self._folder(parts, False)
        out = []
        if folder:
            self._walk(folder, "/".join(parts) + "/" if parts else "", out)
        return sorted(out)


def make(profile, env):
    return DriveTransport(profile, env)
