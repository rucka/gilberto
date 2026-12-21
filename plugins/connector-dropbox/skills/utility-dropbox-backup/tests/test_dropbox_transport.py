import importlib.util
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
CORE = SKILL.parents[2] / "gilberto-core/skills"


class Fake:
    """In-memory Dropbox: files by path, token refresh, scripted failures."""

    def __init__(self):
        self.files, self.sessions, self.log = {}, {}, []
        self.fail = []  # statuses to serve before behaving
        self.token_ok = True
        self.expire_first_token = False
        self.tokens = 0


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

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            fake.log.append(self.path)
            if self.path == "/oauth2/token":
                if not fake.token_ok:
                    return self._send(400, b'{"error":"invalid_grant"}')
                fake.tokens += 1
                return self._send(200, json.dumps({"access_token": f"at{fake.tokens}", "expires_in": 14400}).encode())
            if fake.fail:
                return self._send(fake.fail.pop(0), b'{"error_summary":"x"}')
            if fake.expire_first_token and self.headers["Authorization"] == "Bearer at1":
                return self._send(401, b'{"error":{".tag":"expired_access_token"}}')
            if not self.headers["Authorization"].startswith("Bearer at"):
                return self._send(401)
            arg = json.loads(self.headers.get("Dropbox-API-Arg") or "{}")
            not_found = (409, b'{"error":{".tag":"path","path":{".tag":"not_found"}}}')
            if self.path == "/2/files/upload":
                fake.files[arg["path"]] = body
                return self._send(200, b"{}")
            if self.path == "/2/files/upload_session/start":
                sid = f"s{len(fake.sessions)}"
                fake.sessions[sid] = bytearray(body)
                return self._send(200, json.dumps({"session_id": sid}).encode())
            if self.path == "/2/files/upload_session/append_v2":
                assert arg["cursor"]["offset"] == len(fake.sessions[arg["cursor"]["session_id"]])
                fake.sessions[arg["cursor"]["session_id"]] += body
                return self._send(200, b"null")
            if self.path == "/2/files/upload_session/finish":
                sess = fake.sessions[arg["cursor"]["session_id"]]
                assert arg["cursor"]["offset"] == len(sess)
                fake.files[arg["commit"]["path"]] = bytes(sess) + body
                return self._send(200, b"{}")
            if self.path == "/2/files/download":
                if arg["path"] not in fake.files:
                    return self._send(*not_found)
                return self._send(200, fake.files[arg["path"]], {"Dropbox-API-Result": "{}"})
            j = json.loads(body or b"{}")
            if self.path == "/2/files/get_metadata":
                if j["path"] not in fake.files:
                    return self._send(*not_found)
                return self._send(200, b'{".tag":"file"}')
            if self.path == "/2/files/list_folder":
                top = j["path"] + "/"
                names = sorted(p for p in fake.files if p.startswith(top))
                if not names and j["path"] != "/gilberto-backup":
                    return self._send(*not_found)
                page, rest = names[:2], names[2:]
                fake.pending = rest
                return self._send(200, json.dumps({"entries": [{".tag": "file", "path_display": p} for p in page] + [{".tag": "folder", "path_display": top + "d"}], "has_more": bool(rest), "cursor": "c1"}).encode())
            if self.path == "/2/files/list_folder/continue":
                rest = fake.pending
                return self._send(200, json.dumps({"entries": [{".tag": "file", "path_display": p} for p in rest], "has_more": False}).encode())
            self._send(404)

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
    secrets.set("dropbox", "work-backup", json.dumps({"app_key": "KEY", "refresh_token": "REFRESH-SECRET"}))
    spec = importlib.util.spec_from_file_location("dbx_transport", SKILL / "transport.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.ENV = {"GILBERTO_DROPBOX_URL": server}
    return m


@pytest.fixture
def t(mod):
    return mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None)


def err(fn):
    from _lib.connector import ConnectorError

    with pytest.raises(ConnectorError) as e:
        fn()
    return e.value


def test_contract_roundtrip(t, fake):
    assert not t.exists("v/objects/abc")
    t.put("v/objects/abc", b"data")
    assert t.exists("v/objects/abc") and t.get("v/objects/abc") == b"data"
    assert "/gilberto-backup/v/objects/abc" in fake.files
    assert err(lambda: t.get("v/objects/missing")).code == "not-found"


def test_list_paginates_and_returns_relative_file_keys(t, fake):
    for n in "abcde":
        t.put(f"v/objects/{n}", b"1")
    assert t.list("v/objects/") == [f"v/objects/{n}" for n in "abcde"]
    assert t.list("zzz/") == []
    assert len(t.list("")) == 5


def test_large_object_uses_upload_session(mod, fake, monkeypatch):
    monkeypatch.setattr(mod, "CHUNK", 4)
    t = mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None)
    t.put("v/objects/big", b"0123456789")
    assert fake.files["/gilberto-backup/v/objects/big"] == b"0123456789"
    assert "/2/files/upload_session/start" in fake.log and "/2/files/upload_session/finish" in fake.log


def test_expired_access_token_is_refreshed_once(t, fake):
    fake.expire_first_token = True
    t.put("v/a", b"x")
    assert fake.tokens == 2 and fake.files["/gilberto-backup/v/a"] == b"x"


def test_revoked_refresh_token_is_auth_error(t, fake):
    fake.token_ok = False
    assert err(lambda: t.put("v/a", b"x")).code == "auth"


SCOPES = ("files.content.read", "files.content.write", "files.metadata.read")


def test_setup_guide_requires_exactly_the_three_app_folder_scopes():
    guide = (SKILL / "SKILL.md").read_text()
    sentence = next(l for l in guide.splitlines() if "exactly these scopes" in l).split("exactly these scopes")[1].split(". ")[0]
    assert set(re.findall(r"`([a-z_.]+)`", sentence)) == set(SCOPES)
    assert "scopes the token actually received" in guide and "lock" in guide
    assert "App folder" in guide and "Full Dropbox" not in guide.replace("not Full Dropbox", "")


def test_missing_metadata_scope_is_auth_on_exists_and_list(t, fake):
    t.put("v/objects/abc", b"data")
    for call in (lambda: t.exists("v/objects/abc"), lambda: t.list("v/")):
        for status in (401, 403):
            t._token()
            fake.fail = [status] * 10
            assert err(call).code == "auth"


def test_unregistered_profile_is_auth_error(mod):
    assert err(lambda: mod.DropboxTransport("nope", mod.ENV)).code == "auth"


@pytest.mark.parametrize("status,code", [(401, "auth"), (403, "auth"), (429, "rate-limit"), (500, "provider"), (418, "provider")])
def test_http_errors_are_typed(t, fake, status, code):
    t._token()
    fake.fail = [status] * 10
    assert err(lambda: t.put("v/a", b"x")).code in (code, "auth" if status == 401 else code)


def test_transient_failure_is_retried(t, fake):
    t._token()
    fake.fail = [503, 429]
    t.put("v/a", b"x")
    assert fake.files["/gilberto-backup/v/a"] == b"x"


def test_network_down_is_provider_error(mod):
    t = mod.DropboxTransport("work", {"GILBERTO_DROPBOX_URL": "http://127.0.0.1:1"}, sleep=lambda s: None)
    assert err(lambda: t.get("v/a")).code == "provider"


def test_unsafe_keys_refused(t):
    from _lib.result import MechanicError

    for key in ("../x", "/abs", "a/../b"):
        with pytest.raises(MechanicError) as e:
            t.put(key, b"x")
        assert e.value.code == "UNSAFE_PATH"


def test_non_loopback_override_refused(mod):
    assert err(lambda: mod.DropboxTransport("work", {"GILBERTO_DROPBOX_URL": "https://evil.example"})).code == "provider"


def test_tokens_never_appear_in_errors(t, fake, capsys):
    fake.fail = [500] * 10
    e = err(lambda: t.put("v/a", b"x"))
    out = capsys.readouterr()
    assert not any(s in json.dumps(e.as_dict()) + out.out + out.err for s in ("REFRESH-SECRET", "at1", "KEY"))


def test_backup_engine_roundtrip_through_dropbox(mod, fake, tmp_path):
    from _lib import backup

    root = tmp_path / "vault"
    (root / "_ingest").mkdir(parents=True)
    (root / "_ingest" / "p.md").write_text("pending")
    (root / "anatomy").mkdir()
    (root / "anatomy" / "anatomy.md").write_text("t")
    t = mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None)
    r = backup.run(str(root), t, "vid", now="2026-12-16T10:00:00Z")
    assert r["uploaded"] == 2
    assert backup.run(str(root), t, "vid", now="2026-12-16T11:00:00Z")["uploaded"] == 0
    out = tmp_path / "restored"
    backup.apply_restore(t, "vid", backup.latest(t, "vid"), str(out))
    assert (out / "_ingest" / "p.md").read_text() == "pending"


def test_independent_folders_share_nothing_and_default_is_unchanged(mod, fake):
    a = mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None, folder="team-a")
    b = mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None, folder="team-b")
    d = mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None)
    a.put("v/objects/x", b"A")
    b.put("v/objects/x", b"B")
    d.put("v/objects/x", b"D")
    assert set(fake.files) == {"/team-a/v/objects/x", "/team-b/v/objects/x", "/gilberto-backup/v/objects/x"}
    assert (a.get("v/objects/x"), b.get("v/objects/x"), d.get("v/objects/x")) == (b"A", b"B", b"D")
    assert a.list("") == b.list("") == d.list("") == ["v/objects/x"]
    assert not a.exists("v/objects/y")


@pytest.mark.parametrize("folder", ["../x", "a/b", "", "UP per", "a\\b"])
def test_folder_name_is_validated(mod, folder):
    from _lib.connector import ConnectorError
    from _lib.result import MechanicError

    with pytest.raises((ConnectorError, MechanicError)):
        mod.DropboxTransport("work", mod.ENV, sleep=lambda s: None, folder=folder)


def test_make_passes_the_folder(mod, fake):
    mod.make("work", mod.ENV, "team-a").put("v/k", b"1")
    assert "/team-a/v/k" in fake.files


def test_metadata_checksum_matches_and_detects_corruption(t, monkeypatch):
    import hashlib
    from types import SimpleNamespace
    data = b'backup content'
    expected = hashlib.sha256(hashlib.sha256(data).digest()).hexdigest()
    monkeypatch.setattr(t, '_call', lambda *a, **k: SimpleNamespace(status=200, body=json.dumps({'.tag': 'file', 'content_hash': expected}).encode()))
    assert t.matches('a/b', data, 'unused') is True
    assert t.matches('a/b', b'corrupt', 'unused') is False
    monkeypatch.setattr(t, '_call', lambda *a, **k: SimpleNamespace(status=200, body=b'{".tag":"file"}'))
    assert t.matches('a/b', data, 'unused') is None


def test_dropbox_content_hash_uses_four_mebibyte_blocks(t, monkeypatch):
    import hashlib
    from types import SimpleNamespace
    data = b'a' * (4194304 + 1)
    expected = hashlib.sha256(hashlib.sha256(data[:4194304]).digest() + hashlib.sha256(data[4194304:]).digest()).hexdigest()
    monkeypatch.setattr(t, '_call', lambda *a, **k: SimpleNamespace(status=200, body=json.dumps({'.tag': 'file', 'content_hash': expected}).encode()))
    assert t.matches('a/b', data, 'unused') is True
