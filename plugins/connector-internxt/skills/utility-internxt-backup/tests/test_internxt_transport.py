import importlib.util
import ssl
import subprocess
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

SKILL = Path(__file__).resolve().parents[1]
CORE = SKILL.parents[2] / "gilberto-core/skills"


def certificate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    cert, key = folder / "cert.crt", folder / "key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1", "-keyout", key, "-out", cert],
        capture_output=True, check=True,
    )
    return cert, key


class Dav:
    def __init__(self):
        self.files, self.dirs, self.log = {}, {"/"}, []
        self.fail = []
        self.doctype = False
        self.reject_empty = False


@pytest.fixture
def dav(tmp_path):
    state = Dav()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, body=b""):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _handle(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            path = urllib.parse.unquote(self.path).rstrip("/") or "/"
            state.log.append((self.command, path))
            if state.fail:
                return self._send(state.fail.pop(0))
            parent = path.rsplit("/", 1)[0] or "/"
            if self.command == "MKCOL":
                if path in state.dirs:
                    return self._send(405)
                if parent not in state.dirs:
                    return self._send(409)
                state.dirs.add(path)
                return self._send(201)
            if self.command == "PUT":
                if state.reject_empty and not body:
                    return self._send(400)
                if parent not in state.dirs:
                    return self._send(409)
                state.files[path] = body
                return self._send(201)
            if self.command == "GET":
                return self._send(200, state.files[path]) if path in state.files else self._send(404)
            if self.command == "PROPFIND":
                if path not in state.files and path not in state.dirs:
                    return self._send(404)
                items = [(path, path in state.dirs)]
                if self.headers.get("Depth") == "1":
                    items += [(p, False) for p in state.files if p.rsplit("/", 1)[0] == path] + [(d, True) for d in state.dirs if d != "/" and d != path and d.rsplit("/", 1)[0] == path]
                xml = "".join(f"<D:response><D:href>{escape(urllib.parse.quote(p))}{'/' if d else ''}</D:href><D:propstat><D:prop><D:resourcetype>{'<D:collection/>' if d else ''}</D:resourcetype></D:prop></D:propstat></D:response>" for p, d in items)
                doc = ('<!DOCTYPE x [<!ENTITY a "b">]>' if state.doctype else "") + f'<?xml version="1.0"?><D:multistatus xmlns:D="DAV:">{xml}</D:multistatus>'
                return self._send(207, doc.encode())
            self._send(405)

        do_GET = do_PUT = do_MKCOL = do_PROPFIND = _handle

    cert, key = certificate(tmp_path / ".internxt-cli/certs")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    state.port = srv.server_address[1]
    state.home = tmp_path
    yield state
    srv.shutdown()


@pytest.fixture
def mod(monkeypatch):
    monkeypatch.syspath_prepend(str(CORE))
    spec = importlib.util.spec_from_file_location("internxt_transport", SKILL / "transport.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def t(mod, dav):
    return mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda s: None)


def err(fn):
    from _lib.connector import ConnectorError

    with pytest.raises(ConnectorError) as e:
        fn()
    return e.value


def test_contract_roundtrip_creates_collections_once(t, dav):
    assert not t.exists("v/objects/abc")
    t.put("v/objects/abc", b"data")
    t.put("v/objects/def", b"more")
    assert t.exists("v/objects/abc") and t.get("v/objects/abc") == b"data"
    assert dav.files["/gilberto-backup/v/objects/abc"] == b"data"
    assert [c for c in dav.log if c[0] == "MKCOL"] == [("MKCOL", "/gilberto-backup"), ("MKCOL", "/gilberto-backup/v"), ("MKCOL", "/gilberto-backup/v/objects")]
    assert err(lambda: t.get("v/objects/missing")).code == "not-found"


def test_existing_collections_are_tolerated(mod, dav):
    dav.dirs |= {"/gilberto-backup", "/gilberto-backup/v"}
    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda s: None)
    t.put("v/a", b"x")
    assert t.get("v/a") == b"x"


def test_list_recurses_collections(t, dav):
    for k in ("v/objects/a", "v/objects/b", "v/snapshots/s.json"):
        t.put(k, b"1")
    assert t.list("v/objects/") == ["v/objects/a", "v/objects/b"]
    assert t.list("v/") == ["v/objects/a", "v/objects/b", "v/snapshots/s.json"]
    assert t.list("zzz/") == []
    assert len(t.list("")) == 3


def test_doctype_in_multistatus_is_refused(t, dav):
    t.put("v/a", b"1")
    dav.doctype = True
    assert err(lambda: t.list("v/")).code == "provider"


def test_webdav_down_is_typed_provider_error(mod, dav):
    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": "1"}, sleep=lambda s: None)
    assert err(lambda: t.get("v/a")).code == "provider"


@pytest.mark.parametrize("status,code", [(401, "auth"), (403, "auth"), (429, "rate-limit"), (500, "provider"), (418, "provider")])
def test_http_errors_are_typed(t, dav, status, code):
    dav.fail = [status] * 10
    assert err(lambda: t.put("v/a", b"x")).code == code


def test_transient_failure_is_retried(t, dav):
    dav.fail = [503, 429]
    t.put("v/a", b"x")
    assert t.get("v/a") == b"x"


def test_certificate_mismatch_is_auth(mod, dav, tmp_path):
    other = tmp_path / "other"
    certificate(other / ".internxt-cli/certs")
    t = mod.InternxtTransport("default", {"HOME": str(other), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda s: None)
    assert err(lambda: t.get("v/a")).code == "auth"
    assert dav.log == []  # no request reached the server


def test_missing_cli_session_is_auth(mod, tmp_path):
    assert err(lambda: mod.InternxtTransport("default", {"HOME": str(tmp_path / "none")})).code == "auth"


def test_only_default_profile_and_valid_port(mod, dav):
    assert err(lambda: mod.InternxtTransport("work", {"HOME": str(dav.home)})).code == "profile-unresolved"
    assert err(lambda: mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": "x"})).code == "provider"


def test_unsafe_keys_refused(t):
    from _lib.result import MechanicError

    for key in ("../x", "/abs", "a/../b"):
        with pytest.raises(MechanicError) as e:
            t.put(key, b"x")
        assert e.value.code == "UNSAFE_PATH"


def test_backup_engine_roundtrip_through_internxt(mod, dav, tmp_path):
    from _lib import backup

    root = tmp_path / "vault"
    (root / "_ingest").mkdir(parents=True)
    (root / "_ingest" / "p.md").write_text("pending")
    (root / "anatomy").mkdir()
    (root / "anatomy" / "anatomy.md").write_text("t")
    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda s: None)
    assert backup.run(str(root), t, "vid", now="2026-12-16T10:00:00Z")["uploaded"] == 2
    assert backup.run(str(root), t, "vid", now="2026-12-16T11:00:00Z")["uploaded"] == 0
    out = tmp_path / "restored"
    backup.apply_restore(t, "vid", backup.latest(t, "vid"), str(out))
    assert (out / "_ingest" / "p.md").read_text() == "pending"


def test_independent_folders_share_nothing_and_default_is_unchanged(mod, dav):
    env = {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}
    a = mod.InternxtTransport("default", env, sleep=lambda s: None, folder="team-a")
    b = mod.InternxtTransport("default", env, sleep=lambda s: None, folder="team-b")
    d = mod.make("default", env)
    a.put("v/objects/x", b"A")
    b.put("v/objects/x", b"B")
    d.put("v/objects/x", b"D")
    assert {"/team-a/v/objects/x", "/team-b/v/objects/x", "/gilberto-backup/v/objects/x"} <= set(dav.files)
    assert (a.get("v/objects/x"), b.get("v/objects/x"), d.get("v/objects/x")) == (b"A", b"B", b"D")
    assert a.list("") == b.list("") == d.list("") == ["v/objects/x"]


@pytest.mark.parametrize("folder", ["../x", "a/b", "", "UP per"])
def test_folder_name_is_validated(mod, dav, folder):
    from _lib.connector import ConnectorError
    from _lib.result import MechanicError

    env = {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}
    with pytest.raises((ConnectorError, MechanicError)):
        mod.InternxtTransport("default", env, sleep=lambda s: None, folder=folder)


def test_certificate_is_found_through_userprofile_on_windows(mod, dav, monkeypatch):
    env = {"USERPROFILE": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}  # no HOME, as on Windows
    t = mod.InternxtTransport("default", env, sleep=lambda s: None)
    t.put("v/a", b"x")
    assert t.get("v/a") == b"x"


def test_certificate_falls_back_to_the_user_home_when_env_has_neither(mod, dav, monkeypatch):
    monkeypatch.setenv("HOME", str(dav.home))
    t = mod.InternxtTransport("default", {"GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda s: None)
    t.put("v/a", b"x")
    assert t.get("v/a") == b"x"


EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
EMPTY_KEY = f"vid/objects/{EMPTY}"


def backup_vault(mod, dav, tmp_path):
    root = tmp_path / "vault"
    (root / "_ingest").mkdir(parents=True)
    (root / "_ingest" / ".gitkeep").write_bytes(b"")
    (root / "one.txt").write_bytes(b"x")
    (root / "p.md").write_text("pending")
    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda s: None)
    return root, t


def test_backup_with_zero_length_put_rejected_then_rerun_uploads_nothing(mod, dav, tmp_path):
    from _lib import backup

    dav.reject_empty = True
    root, t = backup_vault(mod, dav, tmp_path)
    assert backup.run(str(root), t, "vid", now="2026-12-16T10:00:00Z")["uploaded"] == 3
    assert backup.run(str(root), t, "vid", now="2026-12-16T11:00:00Z")["uploaded"] == 0
    assert all(body for body in dav.files.values())
    assert [k for k in dav.files if k.startswith("/gilberto-backup/vid/snapshots/")]


def test_full_readback_downloads_every_object_and_rejects_damage(mod, dav, tmp_path, monkeypatch):
    from _lib import backup

    root, t = backup_vault(mod, dav, tmp_path)
    snapshot = backup.run(str(root), t, "vid")["snapshot"]
    dav.log.clear()
    assert backup.verify_snapshot(t, "vid", snapshot, full=True)["integrity"] == "verified"
    objects = {k for k in dav.files if "/objects/" in k}
    assert len(objects) == 3 and objects <= {k for method, k in dav.log if method == "GET"}
    key = next(k for k in objects if dav.files[k] == b"x")
    for data, code in [(b"y", "HASH_MISMATCH"), (b"xx", "HASH_MISMATCH"), (None, "BACKUP_INCOMPLETE")]:
        if data is None:
            del dav.files[key]
        else:
            dav.files[key] = data
        with pytest.raises(backup.MechanicError) as error:
            backup.verify_snapshot(t, "vid", snapshot, full=True)
        assert error.value.code == code

    dav.files[key] = b"x"
    original = t._once

    def timeout(method, path, *args):
        if method == "GET" and path == key:
            raise TimeoutError()
        return original(method, path, *args)

    monkeypatch.setattr(t, "_once", timeout)
    assert err(lambda: backup.verify_snapshot(t, "vid", snapshot, full=True)).code == "provider"


def test_interrupted_object_put_preserves_previous_snapshot(mod, dav, tmp_path, monkeypatch):
    from _lib import backup

    root, t = backup_vault(mod, dav, tmp_path)
    first = backup.run(str(root), t, "vid")["snapshot"]
    (root / "one.txt").write_bytes(b"changed")
    original = t._once

    def interrupt(method, path, *args):
        if method == "PUT" and "/objects/" in path:
            raise ConnectionResetError()
        return original(method, path, *args)

    monkeypatch.setattr(t, "_once", interrupt)
    assert err(lambda: backup.run(str(root), t, "vid")).code == "provider"
    assert backup.list_snapshots(t, "vid") == [{"name": first}]


def test_restore_is_exact_for_empty_and_one_byte_files(mod, dav, tmp_path):
    from _lib import backup

    dav.reject_empty = True
    root, t = backup_vault(mod, dav, tmp_path)
    backup.run(str(root), t, "vid", now="2026-12-16T10:00:00Z")
    out = tmp_path / "restored"
    backup.apply_restore(t, "vid", backup.latest(t, "vid"), str(out))
    assert (out / "_ingest" / ".gitkeep").read_bytes() == b""
    assert (out / "one.txt").read_bytes() == b"x"


def test_marker_is_decoded_only_at_the_empty_key(t, dav):
    t.put(EMPTY_KEY, b"")
    marker = dav.files[f"/gilberto-backup/{EMPTY_KEY}"]
    assert marker and t.get(EMPTY_KEY) == b""
    t.put("vid/objects/other", marker)
    assert t.get("vid/objects/other") == marker


def test_malformed_content_at_the_empty_key_passes_through(t, dav):
    t.put(EMPTY_KEY, b"")
    dav.files[f"/gilberto-backup/{EMPTY_KEY}"] = b"garbage"
    assert t.get(EMPTY_KEY) == b"garbage"


def test_genuine_zero_byte_object_at_the_empty_key_is_accepted(t, dav):
    t.put("vid/a", b"x")
    dav.files[f"/gilberto-backup/{EMPTY_KEY}"] = b""
    assert t.get(EMPTY_KEY) == b""


def test_corrupt_empty_object_fails_restore_then_backup_repairs(mod, dav, tmp_path):
    from _lib import backup
    from _lib.result import MechanicError

    dav.reject_empty = True
    root, t = backup_vault(mod, dav, tmp_path)
    backup.run(str(root), t, "vid", now="2026-12-16T10:00:00Z")
    dav.files[f"/gilberto-backup/{EMPTY_KEY}"] = b"corrupt"
    with pytest.raises(MechanicError):
        backup.apply_restore(t, "vid", backup.latest(t, "vid"), str(tmp_path / "bad"))
    assert backup.run(str(root), t, "vid", now="2026-12-16T11:00:00Z")["repaired"] == 1
    backup.apply_restore(t, "vid", backup.latest(t, "vid"), str(tmp_path / "ok"))
    assert (tmp_path / "ok" / "_ingest" / ".gitkeep").read_bytes() == b""


def test_repair_put_is_single_attempt_on_rate_limit(mod, dav):
    from _lib.connector import ConnectorError

    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda _: None)
    t.put("v/objects/existing", b"existing")  # establish parent collections
    dav.log.clear()
    dav.fail.append(429)
    with pytest.raises(ConnectorError) as e:
        t.put_missing(f"v/objects/{mod.backup.sha256(b'data')}", b"data")
    assert e.value.code == "rate-limit"
    assert [method for method, _ in dav.log] == ["PUT"]
    assert f"/gilberto-backup/v/objects/{mod.backup.sha256(b'data')}" not in dav.files


def test_repair_put_refuses_replacement_response_without_retry(mod, dav):
    from _lib.connector import ConnectorError

    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda _: None)
    t.put("v/objects/existing", b"existing")
    dav.log.clear()
    dav.fail.append(204)
    with pytest.raises(ConnectorError) as e:
        t.put_missing(f"v/objects/{mod.backup.sha256(b'data')}", b"data")
    assert e.value.code == "provider"
    assert [method for method, _ in dav.log] == ["PUT"]


@pytest.mark.parametrize("method,operation", [
    ("GET", lambda t: t.get("v/objects/x")),
    ("PROPFIND", lambda t: t.list("v/objects/")),
    ("PROPFIND", lambda t: t.exists("v/objects/x")),
    ("MKCOL", None),
])
def test_repair_scope_stops_immediately_at_rate_limit(mod, dav, method, operation):
    from _lib.connector import ConnectorError

    t = mod.InternxtTransport("default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(dav.port)}, sleep=lambda _: None)
    dav.fail.extend([429, 500])
    if method == "MKCOL":
        operation = lambda t: t.put_missing(f"v/objects/{mod.backup.sha256(b'data')}", b"data")
    with pytest.raises(ConnectorError) as e, t.repair_session():
        operation(t)
    assert e.value.code == "rate-limit"
    assert [m for m, _ in dav.log] == [method]
    assert dav.fail == [500]
    dav.fail.clear()

    # Normal backup regains its bounded retry semantics after repair exits.
    dav.log.clear()
    dav.fail.extend([429, 404])
    assert not t.exists("v/objects/x")
    assert [m for m, _ in dav.log] == ["PROPFIND", "PROPFIND"]


@pytest.mark.parametrize("visibility_delay", [1, 10])
def test_backup_rechecks_delayed_readback_without_replaying_put(mod, dav, tmp_path, monkeypatch, visibility_delay):
    from _lib import backup
    from _lib.result import MechanicError

    root, transport = backup_vault(mod, dav, tmp_path)
    original = transport._once
    target = None
    writes = []
    unavailable = visibility_delay

    def delayed(method, path, *args, **kwargs):
        nonlocal target, unavailable
        if method == "PUT" and "/objects/" in path:
            writes.append(path)
            if target is None:
                target = path
        if method == "GET" and target is not None and path == target and unavailable:
            unavailable -= 1
            return 404, b""
        return original(method, path, *args, **kwargs)

    monkeypatch.setattr(transport, "_once", delayed)
    if visibility_delay == 1:
        result = backup.run(str(root), transport, "vid")
        assert backup.verify_snapshot(transport, "vid", result["snapshot"], full=True)["integrity"] == "verified"
    else:
        with pytest.raises(MechanicError) as failure:
            backup.run(str(root), transport, "vid")
        assert failure.value.code == "HASH_MISMATCH"
        assert not any("/snapshots/" in path for path in dav.files)
    assert target is not None and writes.count(target) == 1


def test_resumable_repair_avoids_repeated_webdav_folder_listing(mod, dav, tmp_path):
    from _lib import backup, backup_repair_plan

    root, t = backup_vault(mod, dav, tmp_path)
    source = backup.LocalTransport(str(tmp_path / "source"))
    snapshot = backup.run(str(root), source, "vid", now="2026-12-16T10:00:00Z")["snapshot"]
    key = f"vid/snapshots/{snapshot}.json"
    t.put(key, source.get(key))

    def plan():
        return backup_repair_plan.RepairPlan(
            home=str(tmp_path), root=str(root), source=source.base,
            destination={"name": "internxt", "kind": "internxt", "target": "default"},
            vault_id="vid", snapshot=snapshot,
        )

    first = backup.repair_missing(t, source, "vid", snapshot, limit=1, sleep=lambda _: None, plan=plan())
    assert first["inventory_scanned"] and first["uploaded"] == 1
    list_count = dav.log.count(("PROPFIND", "/gilberto-backup/vid/objects"))
    assert list_count == 1
    second = backup.repair_missing(t, source, "vid", snapshot, limit=10, sleep=lambda _: None, plan=plan())
    assert not second["inventory_scanned"] and second["remaining_hints"] == 0
    assert second["coverage"] == "verification-required"
    assert dav.log.count(("PROPFIND", "/gilberto-backup/vid/objects")) == list_count
    assert backup.verify_snapshot(t, "vid", snapshot, full=True)["integrity"] == "verified"


def test_resumable_repair_rejects_a_changed_webdav_endpoint(mod, dav, tmp_path, monkeypatch):
    from _lib import backup, backup_repair_plan
    from _lib.result import MechanicError

    root, transport = backup_vault(mod, dav, tmp_path)
    source = backup.LocalTransport(str(tmp_path / "source"))
    snapshot = backup.run(str(root), source, "vid", now="2026-12-16T10:00:00Z")["snapshot"]
    key = f"vid/snapshots/{snapshot}.json"
    transport.put(key, source.get(key))

    def plan():
        return backup_repair_plan.RepairPlan(
            home=str(tmp_path), root=str(root), source=source.base,
            destination={"name": "internxt", "kind": "internxt", "target": "default"},
            vault_id="vid", snapshot=snapshot,
        )

    backup.repair_missing(transport, source, "vid", snapshot, limit=1, sleep=lambda _: None, plan=plan())
    other_port = 3005 if dav.port != 3005 else 3006
    switched = mod.InternxtTransport(
        "default", {"HOME": str(dav.home), "GILBERTO_INTERNXT_PORT": str(other_port)}, sleep=lambda _: None,
    )
    # Simulate another endpoint serving the same manifest and initial object.
    monkeypatch.setattr(switched, "_once", transport._once)
    dav.log.clear()
    with pytest.raises(MechanicError) as failure:
        backup.repair_missing(switched, source, "vid", snapshot, limit=10, sleep=lambda _: None, plan=plan())
    assert failure.value.code == "BACKUP_REPAIR_PLAN_INVALID"
    assert not any(method in {"PUT", "MKCOL"} for method, _ in dav.log)


def test_seeded_repair_skips_initial_webdav_inventory_but_checks_live_object(mod, dav, tmp_path):
    from _lib import backup, backup_repair_plan

    root, t = backup_vault(mod, dav, tmp_path)
    source = backup.LocalTransport(str(tmp_path / "source"))
    snapshot = backup.run(str(root), source, "vid", now="2026-12-16T10:00:00Z")["snapshot"]
    key = f"vid/snapshots/{snapshot}.json"
    t.put(key, source.get(key))
    manifest = backup.read_snapshot(source, "vid", snapshot)
    digest = manifest["files"][0]["sha256"]
    hint = tmp_path / "hints.txt"
    hint.write_text(digest + "\n")
    object_key = f"vid/objects/{digest}"
    plan = backup_repair_plan.RepairPlan(
        home=str(tmp_path), root=str(root), source=source.base,
        destination={"name": "internxt", "kind": "internxt", "target": "default"},
        vault_id="vid", snapshot=snapshot, seed_hints=str(hint),
    )
    out = backup.repair_missing(t, source, "vid", snapshot, limit=1, sleep=lambda _: None, plan=plan)
    assert out["hints_seeded"] and not out["inventory_scanned"] and out["uploaded"] == 1
    assert out["coverage"] == "verification-required"
    assert dav.log.count(("PROPFIND", "/gilberto-backup/vid/objects")) == 0
    object_path = f"/gilberto-backup/{object_key}"
    assert ("GET", object_path) in dav.log and ("PROPFIND", object_path) in dav.log and ("PUT", object_path) in dav.log
    assert backup.fetch_verified(t, "vid", digest) == source.get(object_key)
