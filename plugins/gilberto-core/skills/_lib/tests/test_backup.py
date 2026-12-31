import json
import os
import sys
from collections import Counter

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


def test_unreadable_subtree_never_publishes_partial_snapshot(vault, dest, monkeypatch):
    scandir = os.scandir

    def deny_notes(path):
        if path == os.path.join(vault, "notes"):
            raise PermissionError(13, "Permission denied", path)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny_notes)
    error = code(lambda: backup.run(vault, dest, VID, now=T0))
    assert error.code == "BACKUP_READ_FAILED"
    assert backup.latest(dest, VID) is None


def test_private_baseline_counts_paths_and_exclusions(vault, dest, tmp_path):
    write(vault, "notes/empty", b"")
    write(vault, "notes/duplicate", "alpha")
    write(vault, "notes/.env")
    write(vault, ".cache/tmp")
    baseline = tmp_path / "baseline.json"
    r = backup.run(vault, dest, VID, now=T0, baseline=str(baseline))
    assert r["files"] == 5 and r["logical_bytes"] == 27
    assert r["excluded_by_reason"] == {"backup lock": 1, "sensitive": 1, "cache": 1}
    inventory = json.loads(baseline.read_text())
    assert inventory["snapshot"] == r["snapshot"] and inventory["vault_id"] == VID
    assert inventory["files"] == backup.read_snapshot(dest, VID, r["snapshot"])["files"]
    if os.name != "nt":
        assert baseline.stat().st_mode & 0o077 == 0
    original = baseline.read_bytes()
    code(lambda: backup.run(vault, dest, VID, now=T1, baseline=str(baseline)))
    assert baseline.read_bytes() == original
    code(lambda: backup.run(vault, dest, VID, now=T1, baseline=os.path.join(vault, "unsafe")))
    assert not os.path.exists(os.path.join(vault, "unsafe"))
    assert backup.latest(dest, VID) == r["snapshot"]


def test_baseline_rejects_vault_case_alias_before_upload(vault, dest, tmp_path):
    alias = tmp_path / "VAULT"
    if not alias.exists():
        pytest.skip("requires a case-insensitive filesystem")
    assert alias.samefile(vault)
    baseline = alias / "notes" / "baseline.json"
    error = code(lambda: backup.run(vault, dest, VID, now=T0, baseline=str(baseline)))
    assert error.code == "BACKUP_BASELINE_INVALID"
    assert not baseline.exists()
    assert not os.path.exists(dest.base)


def test_baseline_detects_source_drift_before_publication(vault, dest, tmp_path, monkeypatch):
    put = dest.put

    def mutate(key, data):
        put(key, data)
        write(vault, "notes/a.md", "bravo")
        write(vault, "new.md")

    monkeypatch.setattr(dest, "put", mutate)
    error = code(lambda: backup.run(vault, dest, VID, now=T0, baseline=str(tmp_path / "baseline")))
    assert error.code == "BACKUP_SOURCE_CHANGED"
    assert backup.latest(dest, VID) is None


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
    assert d.gets == 1  # manifest readback only; object checksum avoids downloads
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


def test_snapshot_manifest_must_be_read_back_before_success(vault, tmp_path):
    class LostManifest(backup.LocalTransport):
        def put(self, key, data):
            if "/snapshots/" not in key:
                super().put(key, data)

    d = LostManifest(str(tmp_path / "d"))
    assert code(lambda: backup.run(vault, d, VID, now=T0)).code == "not-found"
    assert backup.list_snapshots(d, VID) == []


class RemoteRepairFixture:
    verification_scope = "remote"

    def __init__(self, store):
        self.store = store
        self.puts = []

    def get(self, key):
        return self.store.get(key)

    def list(self, prefix):
        return self.store.list(prefix)

    def exists(self, key):
        return self.store.exists(key)

    def put(self, key, data):
        self.puts.append(key)
        self.store.put(key, data)

    def put_missing(self, key, data):
        self.put(key, data)

    def repair_session(self):
        import contextlib
        return contextlib.nullcontext()


def test_repair_pinned_manifest_only_missing_and_resumable(vault, tmp_path):
    source = backup.LocalTransport(str(tmp_path / "source"))
    remote = RemoteRepairFixture(backup.LocalTransport(str(tmp_path / "remote")))
    snapshot = backup.run(vault, source, VID, now=T0)["snapshot"]
    manifest_key = f"{VID}/snapshots/{snapshot}.json"
    manifest = source.get(manifest_key)
    remote.store.put(manifest_key, manifest)
    m = json.loads(manifest)
    key = f"{VID}/objects/{m['files'][0]['sha256']}"
    remote.store.put(key, source.get(key))

    first = backup.repair_missing(remote, source, VID, snapshot, limit=1, sleep=lambda _: None)
    assert first["uploaded"] == 1 and first["remaining_missing"] == 1
    assert key not in remote.puts
    second = backup.repair_missing(remote, source, VID, snapshot, limit=1, sleep=lambda _: None)
    assert second["uploaded"] == 1 and second["remaining_missing"] == 0
    assert remote.store.get(manifest_key) == manifest
    assert backup.verify_snapshot(remote, VID, snapshot, full=True)["integrity"] == "verified"
    assert backup.repair_missing(remote, source, VID, snapshot, limit=1, sleep=lambda _: None)["uploaded"] == 0


def test_repair_refuses_changed_or_corrupt_source_and_provider_rate_limit(vault, tmp_path):
    source = backup.LocalTransport(str(tmp_path / "source"))
    remote = RemoteRepairFixture(backup.LocalTransport(str(tmp_path / "remote")))
    snapshot = backup.run(vault, source, VID, now=T0)["snapshot"]
    manifest_key = f"{VID}/snapshots/{snapshot}.json"
    manifest = source.get(manifest_key)
    remote.store.put(manifest_key, manifest + b" ")
    fn = lambda: backup.repair_missing(remote, source, VID, snapshot, limit=2, sleep=lambda _: None)
    assert code(fn).code == "BACKUP_MANIFEST_CHANGED"
    assert remote.puts == []
    remote.store.put(manifest_key, manifest)

    entries = sorted({f["sha256"] for f in json.loads(manifest)["files"]})
    key = f"{VID}/objects/{entries[0]}"
    raw = source.get(key)
    source.put(key, b"corrupt")
    assert code(fn).code == "HASH_MISMATCH"
    assert remote.puts == []
    source.put(key, raw)

    class RateLimited(RemoteRepairFixture):
        def put(self, key, data):
            if self.puts:
                raise ConnectorError("rate-limit")
            super().put(key, data)

    limited = RateLimited(remote.store)
    err = code(lambda: backup.repair_missing(limited, source, VID, snapshot, limit=2, sleep=lambda _: None))
    assert err.code == "rate-limit" and err.extra["uploaded"] == 1
    assert len(limited.puts) == 1
    assert remote.store.get(manifest_key) == manifest


def test_repair_never_overwrites_valid_objects_even_when_inventory_is_stale(vault, tmp_path):
    source = backup.LocalTransport(str(tmp_path / "source"))
    store = backup.LocalTransport(str(tmp_path / "remote"))
    snapshot = backup.run(vault, source, VID, now=T0)["snapshot"]
    manifest_key = f"{VID}/snapshots/{snapshot}.json"
    manifest = source.get(manifest_key)
    store.put(manifest_key, manifest)
    for f in json.loads(manifest)["files"]:
        key = f"{VID}/objects/{f['sha256']}"
        store.put(key, source.get(key))

    class Stale(RemoteRepairFixture):
        def list(self, prefix):
            return []

    remote = Stale(store)
    result = backup.repair_missing(remote, source, VID, snapshot, limit=10, sleep=lambda _: None)
    assert result["already_present"] == 3 and result["uploaded"] == 0 and remote.puts == []

    class Inconsistent(Stale):
        def get(self, key):
            if "/objects/" in key:
                raise ConnectorError("not-found")
            return super().get(key)
    remote = Inconsistent(store)
    assert code(lambda: backup.repair_missing(remote, source, VID, snapshot, sleep=lambda _: None)).code == "BACKUP_REPAIR_CONFLICT"
    assert remote.puts == []


def test_repair_stops_on_manifest_change_before_write(vault, tmp_path):
    source = backup.LocalTransport(str(tmp_path / "source"))
    store = backup.LocalTransport(str(tmp_path / "remote"))
    snapshot = backup.run(vault, source, VID, now=T0)["snapshot"]
    manifest_key = f"{VID}/snapshots/{snapshot}.json"
    store.put(manifest_key, source.get(manifest_key))

    class Changed(RemoteRepairFixture):
        def list(self, prefix):
            self.store.put(manifest_key, b"different")
            return super().list(prefix)
    remote = Changed(store)
    assert code(lambda: backup.repair_missing(remote, source, VID, snapshot, sleep=lambda _: None)).code == "BACKUP_MANIFEST_CHANGED"
    assert remote.puts == []


def test_verify_refuses_manifest_changed_during_inventory(vault, tmp_path):
    class Changed(backup.LocalTransport):
        mutate = False

        def list(self, prefix):
            result = super().list(prefix)
            if self.mutate:
                self.put(self.manifest_key, b"different")
            return result

    d = Changed(str(tmp_path / "d"))
    snapshot = backup.run(vault, d, VID, now=T0)["snapshot"]
    d.manifest_key = f"{VID}/snapshots/{snapshot}.json"
    d.mutate = True
    assert code(lambda: backup.verify_snapshot(d, VID, snapshot)).code == "BACKUP_MANIFEST_CHANGED"


def test_repair_enters_no_retry_scope_before_first_provider_read(vault, tmp_path):
    import contextlib

    source = backup.LocalTransport(str(tmp_path / "source"))
    store = backup.LocalTransport(str(tmp_path / "remote"))
    snapshot = backup.run(vault, source, VID, now=T0)["snapshot"]
    manifest_key = f"{VID}/snapshots/{snapshot}.json"
    store.put(manifest_key, source.get(manifest_key))

    class Strict(RemoteRepairFixture):
        active = False
        observations = []

        @contextlib.contextmanager
        def repair_session(self):
            self.active = True
            try:
                yield
            finally:
                self.active = False

        def get(self, key):
            assert self.active
            self.observations.append("get")
            return super().get(key)

        def list(self, prefix):
            assert self.active
            self.observations.append("list")
            raise ConnectorError("rate-limit")

    remote = Strict(store)
    err = code(lambda: backup.repair_missing(remote, source, VID, snapshot, sleep=lambda _: None))
    assert err.code == "rate-limit" and remote.observations == ["get", "list"]
    assert remote.puts == [] and not remote.active


def test_packed_backup_reduces_requests_and_preserves_legacy_restore(vault, dest, tmp_path):
    for i in range(512):
        write(vault, f"notes/{i}.txt", f"content {i}")
    write(vault, "notes/duplicate", "alpha")
    write(vault, "notes/empty", b"")
    write(vault, "anatomy/anatomy.md", "# Anatomy")
    legacy = backup.run(vault, dest, VID, now=T0)
    calls = Counter()
    get, put = dest.get, dest.put

    def counted_get(key):
        calls["get"] += "/objects/" in key
        return get(key)

    def counted_put(key, payload):
        calls["put"] += "/objects/" in key
        return put(key, payload)

    dest.get, dest.put = counted_get, counted_put
    fresh = backup.run(vault, dest, VID, now=T1, packed=True)
    assert fresh["uploaded"] <= 32 and calls["put"] == fresh["uploaded"]
    assert calls["get"] <= 2 * 32
    assert fresh["files"] == legacy["files"]
    calls.clear()
    incremental = backup.run(vault, dest, VID, now=T1, packed=True)
    assert incremental["uploaded"] == 0 and calls["put"] == 0
    assert calls["get"] == fresh["uploaded"]
    write(vault, "notes/25.txt", "changed")
    changed = backup.run(vault, dest, VID, now=T1, packed=True)
    assert 1 <= changed["uploaded"] <= 2

    for snapshot in (legacy["snapshot"], fresh["snapshot"]):
        assert backup.verify_snapshot(dest, VID, snapshot, full=True)["integrity"] == "verified"
        target = tmp_path / snapshot
        backup.apply_restore(dest, VID, snapshot, str(target))
        assert (target / "notes/duplicate").read_bytes() == b"alpha"
        assert (target / "notes/empty").read_bytes() == b""
        assert (target / "notes/25.txt").read_bytes() == b"content 25"


def test_packed_integrity_rejects_bad_member_even_under_matching_pack_address(vault, dest, tmp_path):
    name = backup.run(vault, dest, VID, now=T0, packed=True)["snapshot"]
    key = f"{VID}/snapshots/{name}.json"
    manifest = backup.read_snapshot(dest, VID, name)
    digest, members = manifest["packs"].popitem()
    pack = dest.get(f"{VID}/objects/{digest}")
    bad = pack[:-1] + bytes([pack[-1] ^ 1])
    bad_digest = backup.sha256(bad)
    manifest["packs"][bad_digest] = members
    dest.put(f"{VID}/objects/{bad_digest}", bad)
    dest.put(key, json.dumps(manifest).encode())

    assert code(lambda: backup.verify_snapshot(dest, VID, name, full=True)).code == "HASH_MISMATCH"
    target = tmp_path / "restore"
    assert code(lambda: backup.apply_restore(dest, VID, name, str(target))).code == "HASH_MISMATCH"
    assert not (target / "notes/a.md").exists()


def test_packed_transfer_uses_bounded_concurrency_and_publishes_last(vault, tmp_path):
    import threading

    class ConcurrentStore(backup.LocalTransport):
        backup_parallelism = 3

        def __init__(self, base):
            super().__init__(base)
            self.arrived = threading.Barrier(self.backup_parallelism, timeout=2)
            self.guard = threading.Lock()
            self.writes = 0

        def put(self, key, data):
            if "/objects/" in key:
                with self.guard:
                    self.writes += 1
                    wait = self.writes <= self.backup_parallelism
                if wait:
                    self.arrived.wait()
            else:
                assert len(self.list(f"{VID}/objects/")) >= self.backup_parallelism
            super().put(key, data)

    for i in range(32):
        write(vault, f"notes/{i}.txt", f"pack data {i}")
    dest = ConcurrentStore(str(tmp_path / "bounded"))
    fresh = backup.run(vault, dest, VID, packed=True)
    assert dest.writes == fresh["uploaded"]
    assert backup.verify_snapshot(dest, VID, fresh["snapshot"], full=True)["integrity"] == "verified"


def test_packed_large_files_split_restore_and_validate_logical_hash(vault, tmp_path, monkeypatch):
    from _lib import backup_pack

    monkeypatch.setattr(backup_pack, "PACK_LIMIT", 1024)
    secret = bytes(range(256)) * 12 + b"end"
    write(vault, "notes/blob", secret)
    write(vault, "notes/copy", secret)
    source = backup.LocalTransport(str(tmp_path / "source"))
    remote = RemoteRepairFixture(backup.LocalTransport(str(tmp_path / "remote")))
    name = backup.run(vault, source, VID, now=T0, packed=True)["snapshot"]
    key = f"{VID}/snapshots/{name}.json"
    manifest = backup.read_snapshot(source, VID, name)
    logical = backup.sha256(secret)
    segments = manifest["chunks"][logical]
    assert [size for _, size in segments] == [1024, 1024, 1024, 3]
    assert len({digest for digest, _ in segments}) == 2

    remote.put(key, source.get(key))
    repaired = backup.repair_missing(remote, source, VID, name, sleep=lambda _: None)
    assert repaired["uploaded"] == len(objects(source))
    assert backup.verify_snapshot(remote, VID, name, full=True)["integrity"] == "verified"

    target = tmp_path / "restored"
    backup.apply_restore(remote, VID, name, str(target))
    for path in ("notes/blob", "notes/copy"):
        assert (target / path).read_bytes() == secret

    replacement = b"q" * segments[0][1]
    address = backup.sha256(replacement)
    segments[0][0] = address
    remote.put(f"{VID}/objects/{address}", replacement)
    remote.put(key, json.dumps(manifest).encode())
    assert code(lambda: backup.verify_snapshot(remote, VID, name, full=True)).code == "HASH_MISMATCH"


def test_packed_backup_pins_original_bytes_before_upload(vault, tmp_path, monkeypatch):
    remote = RemoteRepairFixture(backup.LocalTransport(str(tmp_path / "remote")))
    for i in range(128):
        write(vault, f"notes/{i}.txt", f"original {i}")
    put = remote.put

    def mutate_on_first_upload(key, data):
        if not remote.puts:
            for i in range(128):
                write(vault, f"notes/{i}.txt", f"updated {i}")
        put(key, data)

    monkeypatch.setattr(remote, "put", mutate_on_first_upload)
    baseline = str(tmp_path / "baseline.json")
    name = backup.run(vault, remote, VID, now=T0, packed=True, baseline=baseline)["snapshot"]
    assert backup.verify_snapshot(remote, VID, name, full=True, baseline=baseline)["integrity"] == "verified"
    target = tmp_path / "restored"
    backup.apply_restore(remote, VID, name, str(target))
    assert (target / "notes/127.txt").read_bytes() == b"original 127"
    with open(os.path.join(vault, "notes/127.txt")) as current:
        assert current.read() == "updated 127"


def test_packed_repair_requires_opt_in_for_sensitive_chunks(vault, tmp_path, monkeypatch):
    from _lib import backup_pack

    monkeypatch.setattr(backup_pack, "PACK_LIMIT", 64)
    write(vault, "_secrets/secret", b"private" * 20)
    source = backup.LocalTransport(str(tmp_path / "source"))
    remote = RemoteRepairFixture(backup.LocalTransport(str(tmp_path / "remote")))
    snapshot = backup.run(vault, source, VID, now=T0, packed=True, include_sensitive=True)["snapshot"]
    key = f"{VID}/snapshots/{snapshot}.json"
    remote.put(key, source.get(key))
    manifest = backup.read_snapshot(source, VID, snapshot)
    for digest in manifest["packs"]:
        address = f"{VID}/objects/{digest}"
        remote.store.put(address, source.get(address))
    remote.puts.clear()

    error = code(lambda: backup.repair_missing(remote, source, VID, snapshot, sleep=lambda _: None))
    assert error.code == "BACKUP_SENSITIVE_REPAIR_REQUIRED" and remote.puts == []
    assert backup.repair_missing(remote, source, VID, snapshot, include_sensitive=True, sleep=lambda _: None)["uploaded"] > 0


def test_full_packed_verification_rejects_duplicate_paths(vault, dest):
    snapshot = backup.run(vault, dest, VID, packed=True)["snapshot"]
    manifest = backup.read_snapshot(dest, VID, snapshot)
    manifest["files"][1]["path"] = manifest["files"][0]["path"]
    dest.put(f"{VID}/snapshots/{snapshot}.json", json.dumps(manifest).encode())
    assert code(lambda: backup.verify_snapshot(dest, VID, snapshot, full=True)).code == "INVALID_SNAPSHOT"


def test_packed_transfer_stops_dispatch_after_any_worker_fails():
    import threading
    import time

    from _lib import backup_pack

    started, dispatched = [], []
    ready = threading.Barrier(3, timeout=2)

    def transfer(job):
        started.append(job)
        if job < 3:
            ready.wait()
        if job == 2:
            raise ValueError("transfer failed")
        time.sleep(0.04)

    def jobs():
        for job in range(8):
            dispatched.append(job)
            yield job

    with pytest.raises(ValueError, match="transfer failed"):
        list(backup_pack.transfer(transfer, jobs(), 3))
    assert set(started) == {0, 1, 2}
    assert dispatched == [0, 1, 2]


def test_packed_chunk_duplicates_are_downloaded_once_for_verify_and_restore(vault, dest, tmp_path, monkeypatch):
    from _lib import backup_pack

    monkeypatch.setattr(backup_pack, "PACK_LIMIT", 1024)
    data = b"z" * 3072
    write(vault, "notes/shared", data)
    snapshot = backup.run(vault, dest, VID, packed=True)["snapshot"]
    key = f"{VID}/objects/{backup.sha256(data[:1024])}"
    gets = Counter()
    get = dest.get

    def count(address):
        gets[address] += 1
        return get(address)

    monkeypatch.setattr(dest, "get", count)
    assert backup.verify_snapshot(dest, VID, snapshot, full=True)["integrity"] == "verified"
    assert gets[key] == 1
    gets.clear()
    target = tmp_path / "restored"
    backup.apply_restore(dest, VID, snapshot, str(target))
    assert gets[key] == 1 and (target / "notes/shared").read_bytes() == data


def test_packed_spool_read_failure_is_structured(vault, dest, monkeypatch):
    import io

    class BrokenSpool(io.BytesIO):
        def read(self, *args):
            raise OSError(5, "spool read failed")

    monkeypatch.setattr(backup.tempfile, "TemporaryFile", BrokenSpool)
    assert code(lambda: backup.run(vault, dest, VID, packed=True)).code == "BACKUP_PREPARE_IO"
    assert backup.latest(dest, VID) is None


def test_isolated_restore_can_retry_after_transient_download_error(vault, tmp_path, monkeypatch):
    remote = RemoteRepairFixture(backup.LocalTransport(str(tmp_path / "remote")))
    baseline = str(tmp_path / "baseline.json")
    snapshot = backup.run(vault, remote, VID, packed=True, baseline=baseline)["snapshot"]
    target = tmp_path / "restored"
    target.mkdir()
    plan = backup.plan_restore(remote, VID, snapshot, str(target), baseline=baseline, source=vault)
    token = backup.restore_plan_token(remote, VID, snapshot, str(target), plan)
    get = remote.get

    def failed(key):
        if "/objects/" in key:
            raise ConnectorError("rate-limit")
        return get(key)

    monkeypatch.setattr(remote, "get", failed)
    with pytest.raises(ConnectorError) as err:
        backup.apply_restore(remote, VID, snapshot, str(target), expected_plan=token, baseline=baseline, source=vault)
    assert err.value.code == "rate-limit"
    assert {p.name for p in target.iterdir()} == {backup.LOCK_NAME}

    monkeypatch.setattr(remote, "get", get)
    retried = backup.plan_restore(remote, VID, snapshot, str(target), baseline=baseline, source=vault)
    new_token = backup.restore_plan_token(remote, VID, snapshot, str(target), retried)
    result = backup.apply_restore(remote, VID, snapshot, str(target), expected_plan=new_token, baseline=baseline, source=vault)
    assert result["files"] == 3


@pytest.mark.parametrize("operation", ["open", "write", "read", "close"])
def test_packed_chunk_cache_failure_is_structured(vault, dest, monkeypatch, operation):
    import errno
    import io

    from _lib import backup_pack

    monkeypatch.setattr(backup_pack, "PACK_LIMIT", 1024)
    write(vault, "notes/duplicate-chunks", b"x" * 3072)
    snapshot = backup.run(vault, dest, VID, packed=True)["snapshot"]

    class Cache(io.BytesIO):
        def write(self, data):
            if operation == "write":
                raise OSError(errno.ENOSPC, "disk full")
            return super().write(data)

        def read(self, size):
            if operation == "read":
                raise OSError(errno.EIO, "disk read failed")
            return super().read(size)

        def close(self):
            if not self.closed and operation == "close":
                super().close()
                raise OSError(errno.EIO, "disk close failed")
            return super().close()

    def create():
        if operation == "open":
            raise OSError(errno.ENOSPC, "disk full")
        return Cache()

    monkeypatch.setattr(backup.tempfile, "TemporaryFile", create)
    error = code(lambda: backup.verify_snapshot(dest, VID, snapshot, full=True))
    assert error.code == "BACKUP_TEMP_IO"


def test_upload_spool_closes_before_manifest_publication(vault, dest, monkeypatch):
    import errno
    import io

    class BrokenClose(io.BytesIO):
        def close(self):
            if not self.closed:
                super().close()
                raise OSError(errno.EIO, "spool close failed")

    monkeypatch.setattr(backup.tempfile, "TemporaryFile", BrokenClose)
    assert code(lambda: backup.run(vault, dest, VID, packed=True)).code == "BACKUP_PREPARE_IO"
    assert backup.latest(dest, VID) is None
