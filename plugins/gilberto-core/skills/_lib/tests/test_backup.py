import json
import os
import sys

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


SKILLS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHILD = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
from _lib import backup
from _lib.result import MechanicError
root, mode = sys.argv[2], sys.argv[3]
try:
    cm = backup.lock(root)
    cm.__enter__()
except MechanicError as e:
    print(e.code, flush=True)
    sys.exit(0)
print("held", os.getpid(), flush=True)
if mode == "crash":
    os._exit(0)  # no finally, no cleanup
if mode == "hold":
    sys.stdin.readline()
else:
    time.sleep(0.2)
"""


def _child(root, mode):
    import subprocess

    return subprocess.Popen([sys.executable, "-c", CHILD, SKILLS, root, mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def test_lock_prevents_overlap_and_is_released(vault, dest):
    p = _child(vault, "hold")
    try:
        held, pid = p.stdout.readline().split()
        assert held == "held"
        e = code(lambda: backup.run(vault, dest, VID, now=T0))
        assert e.code == "BACKUP_LOCKED" and e.extra["pid"] == int(pid)
    finally:
        p.stdin.write("\n")
        p.stdin.flush()
        p.wait(20)
    backup.run(vault, dest, VID, now=T0)


def test_concurrent_runs_never_overlap(vault):
    holder = _child(vault, "hold")
    try:
        assert holder.stdout.readline().split()[0] == "held"
        rivals = [_child(vault, "brief") for _ in range(4)]
        outs = [p.communicate(timeout=30)[0].split()[0] for p in rivals]
        assert outs == ["BACKUP_LOCKED"] * 4  # nobody enters while the holder lives
    finally:
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(20)
    assert _child(vault, "brief").communicate(timeout=30)[0].split()[0] == "held"  # free again once released


def test_lock_of_crashed_holder_is_recovered(vault, dest):
    p = _child(vault, "hold")
    assert p.stdout.readline().split()[0] == "held"
    assert code(lambda: backup.lock(vault).__enter__()).code == "BACKUP_LOCKED"  # control: a live holder blocks
    p.kill()  # no finally, no cleanup
    p.wait(20)
    assert os.path.exists(os.path.join(vault, backup.LOCK_NAME))  # left behind by the crash
    with backup.lock(vault):  # kernel released it: no stale state
        pass
    backup.run(vault, dest, VID, now=T0)


def test_lock_released_after_failure(vault, tmp_path):
    class Down(backup.LocalTransport):
        def put(self, key, data):
            raise ConnectorError("provider", reason="down")

    code(lambda: backup.run(vault, Down(str(tmp_path / "d")), VID, now=T0))
    with backup.lock(vault):
        pass


def test_corrupt_existing_object_is_repaired_and_verified(vault, dest):
    r = backup.run(vault, dest, VID, now=T0)
    f = backup.read_snapshot(dest, VID, r["snapshot"])["files"][0]
    key = f"{VID}/objects/{f['sha256']}"
    dest.put(key, b"corrupted")
    r2 = backup.run(vault, dest, VID, now=T1)
    assert r2["repaired"] == 1 and r2["uploaded"] == 0
    assert backup.fetch_verified(dest, VID, f["sha256"])


def test_corrupt_object_that_cannot_be_repaired_blocks_the_snapshot(vault, tmp_path):
    d = backup.LocalTransport(str(tmp_path / "d"))
    first = backup.run(vault, d, VID, now=T0)["snapshot"]
    f = backup.read_snapshot(d, VID, first)["files"][0]

    class Rot(backup.LocalTransport):
        def put(self, key, data):
            super().put(key, b"rot" if "/objects/" in key else data)

    d.put(f"{VID}/objects/{f['sha256']}", b"corrupted")
    e = code(lambda: backup.run(vault, Rot(str(tmp_path / "d")), VID, now=T1))
    assert e.code == "HASH_MISMATCH"
    assert backup.latest(d, VID) == first


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
class TestSymlinks:
    def test_put_through_symlinked_directory_is_refused(self, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        base = tmp_path / "d"
        (base / "v").mkdir(parents=True)
        os.symlink(outside, base / "v" / "objects")
        assert code(lambda: backup.LocalTransport(str(base)).put("v/objects/abc", b"x")).code == "UNSAFE_PATH"
        assert os.listdir(outside) == []

    def test_put_over_symlinked_file_never_writes_the_target(self, tmp_path):
        outside = tmp_path / "victim.txt"
        outside.write_text("keep")
        base = tmp_path / "d"
        (base / "v").mkdir(parents=True)
        os.symlink(outside, base / "v" / "obj")
        assert code(lambda: backup.LocalTransport(str(base)).put("v/obj", b"x")).code == "UNSAFE_PATH"
        assert outside.read_text() == "keep"

    def test_get_exists_list_ignore_and_refuse_links(self, tmp_path):
        outside = tmp_path / "secret.txt"
        outside.write_text("secret")
        base = tmp_path / "d"
        (base / "v").mkdir(parents=True)
        os.symlink(outside, base / "v" / "leak")
        t = backup.LocalTransport(str(base))
        assert code(lambda: t.get("v/leak")).code == "UNSAFE_PATH"
        assert code(lambda: t.exists("v/leak")).code == "UNSAFE_PATH"
        assert "v/leak" not in t.list("v/")

    def test_list_does_not_follow_linked_directories(self, tmp_path):
        outside = tmp_path / "o"
        outside.mkdir()
        (outside / "x").write_text("x")
        base = tmp_path / "d"
        (base / "v").mkdir(parents=True)
        os.symlink(outside, base / "v" / "dir")
        assert backup.LocalTransport(str(base)).list("v/") == []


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


def test_lock_works_without_pread_pwrite_like_windows(vault, monkeypatch):
    monkeypatch.delattr(os, "pread", raising=False)
    monkeypatch.delattr(os, "pwrite", raising=False)
    with backup.lock(vault):
        with open(os.path.join(vault, backup.LOCK_NAME)) as f:
            assert f.read() == str(os.getpid())
        e = code(lambda: backup.lock(vault).__enter__())
        assert e.code == "BACKUP_LOCKED" and e.extra["pid"] == os.getpid()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
class TestSymlinkedBase:
    def _linked(self, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        link = tmp_path / "link"
        os.symlink(outside, link)
        return outside, link

    def test_symlinked_base_refused_for_every_operation(self, tmp_path):
        outside, link = self._linked(tmp_path)
        t = backup.LocalTransport(str(link))
        for op in (lambda: t.put("v/x", b"1"), lambda: t.get("v/x"), lambda: t.exists("v/x"), lambda: t.list("")):
            assert code(op).code == "UNSAFE_PATH"
        assert os.listdir(outside) == []

    def test_symlinked_ancestor_of_base_refused(self, tmp_path):
        outside, link = self._linked(tmp_path)
        t = backup.LocalTransport(str(link / "gilberto-backup"))
        assert code(lambda: t.put("v/x", b"1")).code == "UNSAFE_PATH"
        assert os.listdir(outside) == []


class Counting(backup.LocalTransport):
    def __init__(self, base):
        super().__init__(base)
        self.gets = 0

    def get(self, key):
        self.gets += 1
        return super().get(key)


def test_unchanged_run_with_a_verified_cache_rechecks_objects(vault, tmp_path):
    d = Counting(str(tmp_path / "d"))
    verified = {}
    backup.run(vault, d, VID, now=T0, verified=verified)
    assert len(verified) == 3
    d.gets = 0
    r = backup.run(vault, d, VID, now=T1, verified=verified)
    assert r["uploaded"] == 0 and r["reused"] == 3 and d.gets >= 3


def test_stale_verification_is_rechecked_and_damage_repaired(vault, tmp_path):
    d = Counting(str(tmp_path / "d"))
    verified = {}
    first = backup.run(vault, d, VID, now=T0, verified=verified)
    f = backup.read_snapshot(d, VID, first["snapshot"])["files"][0]
    d.put(f"{VID}/objects/{f['sha256']}", b"corrupted")
    d.gets = 0
    r = backup.run(vault, d, VID, now="2027-01-30T10:00:00Z", verified=verified)
    assert r["repaired"] == 1 and d.gets >= 3  # older than the verification window: fully re-read
    assert backup.fetch_verified(d, VID, f["sha256"])


def test_missing_object_is_reuploaded_even_when_cached(vault, tmp_path):
    d = Counting(str(tmp_path / "d"))
    verified = {}
    first = backup.run(vault, d, VID, now=T0, verified=verified)
    f = backup.read_snapshot(d, VID, first["snapshot"])["files"][0]
    os.unlink(os.path.join(str(tmp_path / "d"), VID, "objects", f["sha256"]))
    r = backup.run(vault, d, VID, now=T1, verified=verified)
    assert r["uploaded"] == 1 and d.exists(f"{VID}/objects/{f['sha256']}")


def test_fresh_cached_object_corruption_is_repaired(vault, dest):
    verified = {}
    first = backup.run(vault, dest, VID, now=T0, verified=verified)
    entry = backup.read_snapshot(dest, VID, first['snapshot'])['files'][0]
    dest.put(f"{VID}/objects/{entry['sha256']}", b'corrupted')
    result = backup.run(vault, dest, VID, now=T1, verified=verified)
    assert result['repaired'] == 1
    assert backup.fetch_verified(dest, VID, entry['sha256'])


def test_provider_checksum_avoids_download_and_detects_corruption(vault, tmp_path):
    class Checksummed(Counting):
        def matches(self, key, data, digest):
            import hashlib
            try:
                with open(self._path(key), 'rb') as f:
                    return hashlib.sha256(f.read()).hexdigest() == digest
            except FileNotFoundError:
                return False

    d = Checksummed(str(tmp_path / 'd'))
    first = backup.run(vault, d, VID, now=T0)
    f = backup.read_snapshot(d, VID, first['snapshot'])['files'][0]
    d.gets = 0
    assert backup.run(vault, d, VID, now=T1)['reused'] == 3
    assert d.gets == 0
    d.put(f"{VID}/objects/{f['sha256']}", b'corrupted')
    assert backup.run(vault, d, VID, now=T1)['repaired'] == 1
    assert backup.fetch_verified(d, VID, f['sha256'])


def test_first_upload_corruption_does_not_publish_snapshot(vault, tmp_path):
    class Corrupting(backup.LocalTransport):
        def put(self, key, data):
            super().put(key, b'corrupt' if '/objects/' in key else data)

    dest = Corrupting(str(tmp_path / 'd'))
    with pytest.raises(backup.MechanicError) as error:
        backup.run(vault, dest, VID, now=T0)
    assert error.value.code == 'HASH_MISMATCH'
    assert backup.list_snapshots(dest, VID) == []
