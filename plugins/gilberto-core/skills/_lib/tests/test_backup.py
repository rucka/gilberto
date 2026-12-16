import json
import os

import pytest

from _lib import backup
from _lib.connector import ConnectorError
from _lib.result import MechanicError

VID = "vault-1"
T0 = "2026-12-16T10:00:00Z"
T1 = "2026-12-16T11:00:00Z"


def write(root, rel, data="x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return p


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    root.mkdir()
    write(root, "journey/tasks.md", "tasks")
    write(root, "_ingest/pending.pdf", b"%PDF pending")
    write(root, "notes/a.md", "alpha")
    return str(root)


@pytest.fixture
def dest(tmp_path):
    return backup.LocalTransport(str(tmp_path / "dest"))


def code(fn):
    with pytest.raises(MechanicError) as e:
        fn()
    return e.value


def objects(dest):
    return sorted(dest.list(f"{VID}/objects/"))


def test_first_run_uploads_everything_and_writes_manifest_last(vault, dest):
    r = backup.run(vault, dest, VID, now=T0)
    snap = backup.read_snapshot(dest, VID, r["snapshot"])
    assert sorted(f["path"] for f in snap["files"]) == ["_ingest/pending.pdf", "journey/tasks.md", "notes/a.md"]
    assert r["uploaded"] == 3 and r["reused"] == 0
    for f in snap["files"]:
        assert set(f) == {"path", "size", "sha256"}
        assert dest.exists(f"{VID}/objects/{f['sha256']}")
    assert backup.latest(dest, VID) == r["snapshot"]


def test_manifest_is_the_last_put(vault, tmp_path):
    order = []

    class Spy(backup.LocalTransport):
        def put(self, key, data):
            order.append(key)
            super().put(key, data)

    backup.run(vault, Spy(str(tmp_path / "d")), VID, now=T0)
    assert order[-1].startswith(f"{VID}/snapshots/") and all("/objects/" in k for k in order[:-1])


def test_unchanged_second_run_uploads_nothing(vault, dest):
    backup.run(vault, dest, VID, now=T0)
    r = backup.run(vault, dest, VID, now=T1)
    assert r["uploaded"] == 0 and r["reused"] == 3
    assert backup.latest(dest, VID) == r["snapshot"]


def test_edit_uploads_only_changed_file(vault, dest):
    backup.run(vault, dest, VID, now=T0)
    write(vault, "notes/a.md", "alpha edited")
    r = backup.run(vault, dest, VID, now=T1)
    assert r["uploaded"] == 1 and r["reused"] == 2
    assert len(objects(dest)) == 4  # old object kept, never deleted


def test_interrupted_run_leaves_no_manifest_and_previous_latest(vault, tmp_path):
    d = backup.LocalTransport(str(tmp_path / "d"))
    first = backup.run(vault, d, VID, now=T0)["snapshot"]
    write(vault, "notes/b.md", "beta")

    class Flaky(backup.LocalTransport):
        def put(self, key, data):
            if "/snapshots/" in key:
                raise ConnectorError("provider", reason="down")
            super().put(key, data)

    e = code(lambda: backup.run(vault, Flaky(str(tmp_path / "d")), VID, now=T1))
    assert e.code == "provider"
    assert backup.latest(d, VID) == first


def test_excluded_paths_not_backed_up_and_reported(vault, dest):
    write(vault, ".git/HEAD", "ref")
    write(vault, ".cache/x", "c")
    write(vault, "_pre-restore/20261216/notes/a.md", "old")
    write(vault, "notes/.DS_Store", "junk")
    r = backup.run(vault, dest, VID, now=T0)
    snap = backup.read_snapshot(dest, VID, r["snapshot"])
    paths = [f["path"] for f in snap["files"]]
    assert not any(p.startswith((".git/", ".cache/", "_pre-restore/")) or p.endswith(".DS_Store") for p in paths)
    assert {e["path"] for e in snap["excluded"]} >= {".git", ".cache", "_pre-restore", "notes/.DS_Store"}
    assert all(e["reason"] for e in snap["excluded"])


def test_ingest_is_included(vault, dest):
    r = backup.run(vault, dest, VID, now=T0)
    assert "_ingest/pending.pdf" in [f["path"] for f in backup.read_snapshot(dest, VID, r["snapshot"])["files"]]


def test_sensitive_in_vault_excluded_disclosed_and_opt_in(vault, dest):
    write(vault, "_secrets/google.env", "TOKEN=abc")
    r = backup.run(vault, dest, VID, now=T0)
    snap = backup.read_snapshot(dest, VID, r["snapshot"])
    assert "_secrets/google.env" not in [f["path"] for f in snap["files"]]
    assert r["sensitive_excluded"] == ["_secrets/google.env"]
    assert {"path": "_secrets/google.env", "reason": "sensitive"} in snap["excluded"]
    r2 = backup.run(vault, dest, VID, now=T1, include_sensitive=True)
    assert "_secrets/google.env" in [f["path"] for f in backup.read_snapshot(dest, VID, r2["snapshot"])["files"]]
    assert r2["sensitive_excluded"] == []


def test_symlinks_are_skipped(vault, dest, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    os.symlink(outside, os.path.join(vault, "notes", "link.md"))
    r = backup.run(vault, dest, VID, now=T0)
    snap = backup.read_snapshot(dest, VID, r["snapshot"])
    assert "notes/link.md" not in [f["path"] for f in snap["files"]]
    assert {"path": "notes/link.md", "reason": "symlink"} in snap["excluded"]


def test_manifest_holds_no_secret_or_absolute_path(vault, dest, tmp_path):
    r = backup.run(vault, dest, VID, now=T0)
    raw = dest.get(f"{VID}/snapshots/{r['snapshot']}.json").decode()
    assert str(tmp_path) not in raw
    assert set(json.loads(raw)) >= {"version", "vault_id", "created", "files", "excluded"}


def test_lock_prevents_overlap_and_is_released(vault, dest):
    lock = os.path.join(vault, backup.LOCK_NAME)
    with open(lock, "w") as f:
        f.write(str(os.getpid()))
    assert code(lambda: backup.run(vault, dest, VID, now=T0)).code == "BACKUP_LOCKED"
    os.unlink(lock)
    backup.run(vault, dest, VID, now=T0)
    assert not os.path.exists(lock)


def test_lock_released_after_failure(vault, tmp_path):
    class Down(backup.LocalTransport):
        def put(self, key, data):
            raise ConnectorError("provider", reason="down")

    code(lambda: backup.run(vault, Down(str(tmp_path / "d")), VID, now=T0))
    assert not os.path.exists(os.path.join(vault, backup.LOCK_NAME))


@pytest.mark.skipif(not hasattr(os, "fork"), reason="posix only")
def test_stale_lock_of_dead_process_is_reclaimed(vault, dest):
    pid = os.fork()
    if pid == 0:
        os._exit(0)
    os.waitpid(pid, 0)
    with open(os.path.join(vault, backup.LOCK_NAME), "w") as f:
        f.write(str(pid))
    backup.run(vault, dest, VID, now=T0)


@pytest.mark.parametrize("bad", ["../x", "/etc/passwd", "a/../../x", "a\\b", "C:/x", "a/\x00b", "", ".", "a//b"])
def test_unsafe_relative_paths_rejected(bad):
    assert code(lambda: backup.safe_rel(bad)).code == "UNSAFE_PATH"


def test_safe_rel_accepts_normal_paths():
    assert backup.safe_rel("notes/a b.md") == "notes/a b.md"


def test_read_snapshot_rejects_unsafe_manifest_path(vault, dest):
    dest.put(f"{VID}/snapshots/evil.json", json.dumps({"version": 1, "vault_id": VID, "created": T0, "files": [{"path": "../x", "size": 1, "sha256": "0" * 64}], "excluded": []}).encode())
    assert code(lambda: backup.read_snapshot(dest, VID, "evil")).code == "UNSAFE_PATH"


def test_fetch_verified_detects_hash_mismatch(vault, dest):
    r = backup.run(vault, dest, VID, now=T0)
    f = backup.read_snapshot(dest, VID, r["snapshot"])["files"][0]
    dest.put(f"{VID}/objects/{f['sha256']}", b"tampered")
    assert code(lambda: backup.fetch_verified(dest, VID, f["sha256"])).code == "HASH_MISMATCH"


def test_local_transport_contract(tmp_path):
    t = backup.LocalTransport(str(tmp_path / "d"))
    assert not t.exists("a/b")
    t.put("a/b", b"1")
    t.put("a/c", b"2")
    assert t.exists("a/b") and t.get("a/b") == b"1"
    assert t.list("a/") == ["a/b", "a/c"]
    assert t.list("zzz/") == []
    assert code(lambda: t.get("a/missing")).code == "not-found"


@pytest.mark.parametrize("key", ["../x", "/abs", "a/../../b"])
def test_local_transport_rejects_unsafe_keys(tmp_path, key):
    assert code(lambda: backup.LocalTransport(str(tmp_path / "d")).put(key, b"x")).code == "UNSAFE_PATH"


def test_local_transport_unwritable_destination_is_provider_error(tmp_path):
    f = tmp_path / "file"
    f.write_text("x")
    assert code(lambda: backup.LocalTransport(str(f / "sub")).put("a", b"x")).code == "provider"
