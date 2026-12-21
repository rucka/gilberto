import importlib.util
import json
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
CORE = SKILL.parents[2] / "gilberto-core/skills"
FOLDER = "application/vnd.google-apps.folder"
SCOPE = "https://www.googleapis.com/auth/drive.file"


class Fake:
    def __init__(self):
        self.nodes, self.sessions, self.log = {}, {}, []
        self.fail = []
        self.fail_body = b'{"error":{"errors":[{"reason":"backendError"}]}}'
        self.token_ok = True
        self.expire_first = False
        self.tokens = 0
        self.token_scope = None
        self.page_size = 2
        self.n = 0

    def new(self, name, parent, mime="application/octet-stream", data=b""):
        self.n += 1
        nid = f"id{self.n}"
        self.nodes[nid] = {"name": name, "parent": parent, "mime": mime, "data": data}
        return nid


@pytest.fixture
def fake():
    return Fake()


@pytest.fixture
def server(fake):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, body=b"", headers=None):
            self.send_response(status)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, status=200, headers=None):
            self._send(status, json.dumps(obj).encode(), headers)

        def _handle(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            u = urllib.parse.urlparse(self.path)
            qs = dict(urllib.parse.parse_qsl(u.query))
            fake.log.append((self.command, u.path))
            if u.path == "/token":
                if not fake.token_ok:
                    return self._json({"error": "invalid_grant"}, 400)
                fake.tokens += 1
                extra = {} if fake.token_scope is None else {"scope": fake.token_scope}
                return self._json({"access_token": f"at{fake.tokens}", **extra})
            if fake.fail:
                return self._send(fake.fail.pop(0), fake.fail_body)
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer at") or (fake.expire_first and auth == "Bearer at1"):
                return self._send(401, b"{}")
            base = f"http://127.0.0.1:{self.server.server_address[1]}"
            if self.command == "GET" and u.path == "/drive/v3/files":
                q = qs["q"]
                parents = re.findall(r"'([^']+)' in parents", q)
                items = [(i, n) for i, n in fake.nodes.items() if n["parent"] in parents]
                m = re.search(r"name = '((?:[^'\\]|\\.)*)'", q)
                if m:
                    items = [(i, n) for i, n in items if n["name"] == m.group(1).replace("\\'", "'").replace("\\\\", "\\")]
                if "mimeType = " in q:
                    items = [(i, n) for i, n in items if n["mime"] == FOLDER]
                if "mimeType != " in q:
                    items = [(i, n) for i, n in items if n["mime"] != FOLDER]
                start = int(qs.get("pageToken", 0))
                page = items[start:start + fake.page_size] if "name = " not in q else items[: int(qs.get("pageSize", 1))]
                out = {"files": [{"id": i, "name": n["name"], "mimeType": n["mime"]} for i, n in page]}
                if start + fake.page_size < len(items) and "name = " not in q:
                    out["nextPageToken"] = str(start + fake.page_size)
                return self._json(out)
            if self.command == "POST" and u.path == "/drive/v3/files":
                meta = json.loads(body)
                return self._json({"id": fake.new(meta["name"], meta["parents"][0], meta["mimeType"])})
            if u.path.startswith("/upload/drive/v3/files") and qs.get("uploadType") == "resumable":
                meta = json.loads(body or b"{}")
                fid = u.path.rsplit("/", 1)[1] if u.path.count("/") == 5 else None
                sid = f"sess{len(fake.sessions)}"
                fake.sessions[sid] = (fid, meta)
                return self._send(200, b"{}", {"Location": f"{base}/session/{sid}"})
            if self.command == "PUT" and u.path.startswith("/session/"):
                fid, meta = fake.sessions[u.path.rsplit("/", 1)[1]]
                if fid:
                    fake.nodes[fid]["data"] = body
                else:
                    fake.new(meta["name"], meta["parents"][0], data=body)
                return self._json({"id": "x"})
            if self.command == "GET" and u.path.startswith("/drive/v3/files/") and qs.get("alt") == "media":
                return self._send(200, fake.nodes[u.path.rsplit("/", 1)[1]]["data"])
            if self.command == "GET" and u.path.startswith("/drive/v3/files/"):
                import hashlib
                data = fake.nodes[u.path.rsplit("/", 1)[1]]["data"]
                return self._json({"sha256Checksum": hashlib.sha256(data).hexdigest()})
            self._send(404)

        do_GET = do_POST = do_PATCH = do_PUT = _handle

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def mod(monkeypatch, tmp_path, server):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.syspath_prepend(str(CORE))
    from _lib import secrets

    monkeypatch.setattr(secrets, "_kc", lambda *a: None)
    secrets.set("google", "work-backup", json.dumps({"client_id": "CID", "client_secret": "CSECRET", "refresh_token": "REFRESH-SECRET", "scopes": [SCOPE]}))
    spec = importlib.util.spec_from_file_location("drive_transport", SKILL / "transport.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.ENV = {"GILBERTO_GOOGLE_URL": server}
    return m


@pytest.fixture
def t(mod):
    return mod.DriveTransport("work", mod.ENV, sleep=lambda s: None)


def err(fn):
    from _lib.connector import ConnectorError

    with pytest.raises(ConnectorError) as e:
        fn()
    return e.value


@pytest.mark.parametrize("scope", [
    "https://www.googleapis.com/auth/drive",
    SCOPE + " https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
    "",
    7,
])
def test_conflicting_granted_scope_is_auth_before_any_drive_call(t, fake, scope):
    fake.token_scope = scope
    assert err(lambda: t.put("v/a", b"x")).code == "auth"
    assert err(lambda: t.exists("v/a")).code == "auth"
    assert {path for _, path in fake.log} == {"/token"}
    assert not fake.nodes


@pytest.mark.parametrize("scope", [None, SCOPE])
def test_omitted_or_matching_granted_scope_is_accepted(t, fake, scope):
    fake.token_scope = scope
    t.put("v/a", b"x")
    assert t.get("v/a") == b"x"


def test_contract_roundtrip_and_overwrite(t, fake):
    assert not t.exists("v/objects/abc")
    t.put("v/objects/abc", b"data")
    assert t.exists("v/objects/abc") and t.get("v/objects/abc") == b"data"
    t.put("v/objects/abc", b"newer")
    assert t.get("v/objects/abc") == b"newer"
    assert sum(1 for n in fake.nodes.values() if n["name"] == "abc") == 1
    assert err(lambda: t.get("v/objects/missing")).code == "not-found"
    assert err(lambda: t.get("nofolder/x")).code == "not-found"


def test_folders_are_created_once_under_the_backup_root(t, fake):
    t.put("v/objects/a", b"1")
    t.put("v/objects/b", b"2")
    t.put("v/snapshots/s.json", b"3")
    folders = sorted(n["name"] for n in fake.nodes.values() if n["mime"] == FOLDER)
    assert folders == ["gilberto-backup", "objects", "snapshots", "v"]


def test_list_walks_folders_with_pagination(t, fake):
    for n in "abcde":
        t.put(f"v/objects/{n}", b"1")
    t.put("v/snapshots/s1.json", b"1")
    assert t.list("v/objects/") == [f"v/objects/{n}" for n in "abcde"]
    assert t.list("v/snapshots/") == ["v/snapshots/s1.json"]
    assert t.list("zzz/") == []
    assert len(t.list("")) == 6


def test_quote_in_name_is_escaped(t, fake):
    t.put("v/it's.md", b"x")
    assert t.exists("v/it's.md") and t.get("v/it's.md") == b"x"


def test_expired_access_token_is_refreshed_once(t, fake):
    fake.expire_first = True
    t.put("v/a", b"x")
    assert fake.tokens == 2 and t.get("v/a") == b"x"


def test_revoked_refresh_token_is_auth(t, fake):
    fake.token_ok = False
    assert err(lambda: t.exists("v/a")).code == "auth"


@pytest.mark.parametrize("profile", ["nope"])
def test_unregistered_profile_is_auth(mod, profile):
    assert err(lambda: mod.DriveTransport(profile, mod.ENV)).code == "auth"


def test_broader_scope_profile_is_refused(mod):
    from _lib import secrets

    secrets.set("google", "wide-backup", json.dumps({"client_id": "a", "client_secret": "b", "refresh_token": "c", "scopes": [SCOPE, "https://www.googleapis.com/auth/drive"]}))
    assert err(lambda: mod.DriveTransport("wide", mod.ENV)).code == "auth"


@pytest.mark.parametrize("status,code", [(403, "auth"), (429, "rate-limit"), (500, "provider"), (418, "provider")])
def test_http_errors_are_typed(t, fake, status, code):
    t._token()
    fake.fail = [status] * 10
    assert err(lambda: t.exists("v/a")).code == code


def test_transient_failure_is_retried(t, fake):
    t._token()
    fake.fail = [503, 429]
    t.put("v/a", b"x")
    assert t.get("v/a") == b"x"


def test_network_down_is_provider_error(mod):
    t = mod.DriveTransport("work", {"GILBERTO_GOOGLE_URL": "http://127.0.0.1:1"}, sleep=lambda s: None)
    assert err(lambda: t.exists("v/a")).code == "provider"


def test_unsafe_keys_and_remote_override_refused(t, mod):
    from _lib.result import MechanicError

    with pytest.raises(MechanicError) as e:
        t.put("../x", b"x")
    assert e.value.code == "UNSAFE_PATH"
    assert err(lambda: mod.DriveTransport("work", {"GILBERTO_GOOGLE_URL": "https://evil.example"})).code == "provider"


def test_secrets_never_appear_in_errors(t, fake, capsys):
    t._token()
    fake.fail = [500] * 10
    e = err(lambda: t.put("v/a", b"x"))
    out = capsys.readouterr()
    assert not any(s in json.dumps(e.as_dict()) + out.out + out.err for s in ("REFRESH-SECRET", "CSECRET", "at1"))


def test_backup_engine_roundtrip_through_drive(mod, fake, tmp_path):
    from _lib import backup

    root = tmp_path / "vault"
    (root / "_ingest").mkdir(parents=True)
    (root / "_ingest" / "p.md").write_text("pending")
    (root / "anatomy").mkdir()
    (root / "anatomy" / "anatomy.md").write_text("t")
    t = mod.DriveTransport("work", mod.ENV, sleep=lambda s: None)
    assert backup.run(str(root), t, "vid", now="2026-12-16T10:00:00Z")["uploaded"] == 2
    assert backup.run(str(root), t, "vid", now="2026-12-16T11:00:00Z")["uploaded"] == 0
    out = tmp_path / "restored"
    backup.apply_restore(t, "vid", backup.latest(t, "vid"), str(out))
    assert (out / "_ingest" / "p.md").read_text() == "pending"


def test_independent_folders_share_nothing_and_default_is_unchanged(mod, fake):
    a = mod.DriveTransport("work", mod.ENV, sleep=lambda s: None, folder="team-a")
    b = mod.DriveTransport("work", mod.ENV, sleep=lambda s: None, folder="team-b")
    d = mod.DriveTransport("work", mod.ENV, sleep=lambda s: None)
    a.put("v/objects/x", b"A")
    b.put("v/objects/x", b"B")
    d.put("v/objects/x", b"D")
    roots = sorted(n["name"] for n in fake.nodes.values() if n["parent"] == "root")
    assert roots == ["gilberto-backup", "team-a", "team-b"]
    assert (a.get("v/objects/x"), b.get("v/objects/x"), d.get("v/objects/x")) == (b"A", b"B", b"D")
    assert a.list("") == b.list("") == d.list("") == ["v/objects/x"]


@pytest.mark.parametrize("folder", ["../x", "a/b", "", "UP per"])
def test_folder_name_is_validated(mod, folder):
    from _lib.connector import ConnectorError
    from _lib.result import MechanicError

    with pytest.raises((ConnectorError, MechanicError)):
        mod.DriveTransport("work", mod.ENV, sleep=lambda s: None, folder=folder)


def test_duplicate_folders_never_hide_snapshots(t, fake):
    """Two same-named folders (an earlier racing client) must not make objects invisible to get/exists/list."""
    r1 = fake.new("gilberto-backup", "root", FOLDER)
    r2 = fake.new("gilberto-backup", "root", FOLDER)
    for r, name in ((r1, "s1.json"), (r2, "s2.json")):
        v = fake.new("v", r, FOLDER)
        s = fake.new("snapshots", v, FOLDER)
        fake.new(name, s, data=name.encode())
    assert t.list("v/snapshots/") == ["v/snapshots/s1.json", "v/snapshots/s2.json"]
    assert t.exists("v/snapshots/s1.json") and t.exists("v/snapshots/s2.json")
    assert t.get("v/snapshots/s2.json") == b"s2.json"


def test_folder_create_racing_another_client_converges_on_one_folder(mod, fake):
    """A competitor creates the same folder between our find and our create: both must keep seeing each other's objects."""
    a = mod.DriveTransport("work", mod.ENV, sleep=lambda s: None)
    b = mod.DriveTransport("work", mod.ENV, sleep=lambda s: None)
    real = a._find
    state = {"armed": True}

    def racing(name, parent, folder=None):
        found = real(name, parent, folder)
        if folder and not found and state["armed"] and name == "gilberto-backup":
            state["armed"] = False
            b.put("v/objects/theirs", b"B")  # the competitor creates the tree first
        return found

    a._find = racing
    a.put("v/objects/mine", b"A")
    assert a.get("v/objects/theirs") == b"B" and b.get("v/objects/mine") == b"A"
    assert a.list("v/objects/") == ["v/objects/mine", "v/objects/theirs"] == b.list("v/objects/")


def test_find_is_not_limited_to_one_result_when_folders_are_duplicated(t, fake):
    r = fake.new("gilberto-backup", "root", FOLDER)
    fake.new("v", r, FOLDER)
    fake.new("v", r, FOLDER)  # duplicate sibling, created later
    fake.new("a.md", [i for i, n in fake.nodes.items() if n["name"] == "v"][-1], data=b"in-the-duplicate")
    assert t.get("v/a.md") == b"in-the-duplicate"


def test_storage_quota_exceeded_is_a_provider_error_not_auth(t, fake):
    t._token()
    fake.fail = [403] * 10
    fake.fail_body = b'{"error":{"errors":[{"reason":"storageQuotaExceeded"}]}}'
    e = err(lambda: t.put("v/a", b"x"))
    assert e.code == "provider" and "storage" in e.as_dict()["reason"].lower()


def test_metadata_sha256_matches_and_missing_falls_back(t, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(t, '_folder', lambda *a: ['folder'])
    monkeypatch.setattr(t, '_find', lambda *a: ['id'])
    monkeypatch.setattr(t, '_call', lambda *a, **k: SimpleNamespace(body=b'{"sha256Checksum":"good"}'))
    assert t.matches('a/b', b'bytes', 'good') is True
    assert t.matches('a/b', b'bytes', 'bad') is False
    monkeypatch.setattr(t, '_call', lambda *a, **k: SimpleNamespace(body=b'{}'))
    assert t.matches('a/b', b'bytes', 'good') is None
