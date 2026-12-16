import os
import sys

import pytest

from _lib import backup
from _lib.connector import ConnectorError
from _lib.result import MechanicError

VID = "v1"
T0, T1, T2 = "2026-12-16T10:00:00Z", "2026-12-16T11:00:00Z", "2026-12-16T12:00:00Z"


def write(root, rel, data="x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())


def read(root, rel):
    with open(os.path.join(root, rel), "rb") as f:
        return f.read()


def tree(root):
    out = {}
    for d, _, names in os.walk(root):
        for n in names:
            p = os.path.join(d, n)
            out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out


def code(fn):
    with pytest.raises(MechanicError) as e:
        fn()
    return e.value


@pytest.fixture
def src(tmp_path):
    root = str(tmp_path / "src")
    write(root, "anatomy/anatomy.md", "types")
    write(root, "_ingest/pending.pdf", b"%PDF pending")
    write(root, "notes/a.md", "alpha")
    write(root, "notes/dup.md", "alpha")
    return root


@pytest.fixture
def dest(tmp_path):
    return backup.LocalTransport(str(tmp_path / "dest"))


@pytest.fixture
def snap(src, dest):
    return backup.run(src, dest, VID, now=T0)["snapshot"]


def test_real_roundtrip_to_a_fresh_machine_reconstructs_every_included_file(src, dest, snap, tmp_path):
    target = str(tmp_path / "new")
    r = backup.apply_restore(dest, VID, snap, target, now=T1)
    assert {k: v for k, v in tree(target).items() if k != backup.LOCK_NAME} == {k: v for k, v in tree(src).items() if k != backup.LOCK_NAME}
    assert read(target, "_ingest/pending.pdf") == b"%PDF pending"
    assert sorted(r["restored"]) == ["_ingest/pending.pdf", "anatomy/anatomy.md", "notes/a.md", "notes/dup.md"]
    assert r["overwritten"] == [] and r["pre_restore"] is None


def test_preview_classifies_and_writes_nothing(src, dest, snap):
    write(src, "notes/a.md", "local edit")
    write(src, "notes/local-only.md", "mine")
    os.unlink(os.path.join(src, "notes/dup.md"))
    before = tree(src)
    p = backup.plan_restore(dest, VID, snap, src)
    assert [f["path"] for f in p["overwrite"]] == ["notes/a.md"]
    assert [f["path"] for f in p["new"]] == ["notes/dup.md"]
    assert sorted(f["path"] for f in p["unchanged"]) == ["_ingest/pending.pdf", "anatomy/anatomy.md"]
    assert p["local_only"] == ["notes/local-only.md"]
    assert tree(src) == before


def test_apply_copies_overwritten_aside_and_keeps_local_only(src, dest, snap):
    write(src, "notes/a.md", "local edit")
    write(src, "notes/local-only.md", "mine")
    r = backup.apply_restore(dest, VID, snap, src, now=T1)
    assert read(src, "notes/a.md") == b"alpha"
    assert read(src, "_pre-restore/20261216T110000Z/notes/a.md") == b"local edit"
    assert read(src, "notes/local-only.md") == b"mine"
    assert r["overwritten"] == ["notes/a.md"] and r["local_only"] == ["notes/local-only.md"]
    assert r["pre_restore"] == "_pre-restore/20261216T110000Z"


def test_restore_never_deletes(src, dest, snap):
    write(src, "extra/x.md", "x")
    before = set(tree(src))
    backup.apply_restore(dest, VID, snap, src, now=T1)
    assert before <= set(tree(src))


def test_hash_mismatch_aborts_and_writes_nothing(src, dest, snap, tmp_path):
    write(src, "notes/a.md", "local edit")
    digest = backup.sha256(b"alpha")
    dest.put(f"{VID}/objects/{digest}", b"tampered")
    before = tree(src)
    assert code(lambda: backup.apply_restore(dest, VID, snap, src, now=T1)).code == "HASH_MISMATCH"
    assert tree(src) == before
    assert not [n for n in os.listdir(src) if n.startswith(backup.STAGING)]


def test_hash_mismatch_on_fresh_target_leaves_it_empty(src, dest, snap, tmp_path):
    dest.put(f"{VID}/objects/{backup.sha256(b'alpha')}", b"tampered")
    target = str(tmp_path / "new")
    assert code(lambda: backup.apply_restore(dest, VID, snap, target, now=T1)).code == "HASH_MISMATCH"
    assert [n for n in os.listdir(target) if n != backup.LOCK_NAME] == []


def test_missing_object_aborts(src, dest, snap, tmp_path):
    os.unlink(os.path.join(dest.base, VID, "objects", backup.sha256(b"alpha")))
    target = str(tmp_path / "new")
    e = None
    with pytest.raises(ConnectorError) as exc:
        backup.apply_restore(dest, VID, snap, target, now=T1)
    assert exc.value.code == "not-found"
    assert [n for n in os.listdir(target) if n != backup.LOCK_NAME] == []


def test_non_vault_non_empty_target_refused(src, dest, snap, tmp_path):
    target = tmp_path / "docs"
    target.mkdir()
    (target / "mine.txt").write_text("x")
    assert code(lambda: backup.apply_restore(dest, VID, snap, str(target))).code == "RESTORE_TARGET_REFUSED"
    assert code(lambda: backup.plan_restore(dest, VID, snap, str(target))).code == "RESTORE_TARGET_REFUSED"
    assert os.listdir(target) == ["mine.txt"]


@pytest.mark.parametrize("bad", ["../escape.md", "/abs.md", "a/../../x", "a\\b"])
def test_unsafe_manifest_path_refused_before_any_write(src, dest, tmp_path, bad):
    import json

    dest.put(f"{VID}/snapshots/evil.json", json.dumps({"version": 1, "vault_id": VID, "created": T0, "files": [{"path": bad, "size": 1, "sha256": "0" * 64}], "excluded": []}).encode())
    target = str(tmp_path / "new")
    assert code(lambda: backup.apply_restore(dest, VID, "evil", target)).code == "UNSAFE_PATH"
    assert not os.path.exists(os.path.join(tmp_path, "escape.md"))


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlinked_directory_in_target_is_never_followed(src, dest, snap, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    target = tmp_path / "vault"
    write(str(target), "anatomy/anatomy.md", "types")
    os.symlink(outside, target / "notes")
    assert code(lambda: backup.apply_restore(dest, VID, snap, str(target), now=T1)).code == "UNSAFE_PATH"
    assert os.listdir(outside) == []


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlinked_file_in_target_is_never_overwritten(src, dest, snap, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    target = tmp_path / "vault"
    write(str(target), "anatomy/anatomy.md", "types")
    os.makedirs(target / "notes")
    os.symlink(victim, target / "notes" / "a.md")
    assert code(lambda: backup.apply_restore(dest, VID, snap, str(target), now=T1)).code == "UNSAFE_PATH"
    assert victim.read_text() == "keep"


def test_manifest_exclusions_are_reported(src, dest, tmp_path):
    write(src, "_secrets/k.env", "T=1")
    s = backup.run(src, dest, VID, now=T0)["snapshot"]
    p = backup.plan_restore(dest, VID, s, str(tmp_path / "new"))
    assert {"path": "_secrets/k.env", "reason": "sensitive"} in p["excluded"]


def test_restored_pre_restore_copies_are_not_backed_up_again(src, dest, snap):
    write(src, "notes/a.md", "edit")
    backup.apply_restore(dest, VID, snap, src, now=T1)
    r = backup.run(src, dest, VID, now=T2)
    paths = [f["path"] for f in backup.read_snapshot(dest, VID, r["snapshot"])["files"]]
    assert not any(p.startswith("_pre-restore") for p in paths)


def test_failed_apply_rolls_back_to_the_exact_prior_state(src, dest, snap, tmp_path, monkeypatch):
    target = str(tmp_path / "vault")
    write(target, "anatomy/anatomy.md", "types")
    write(target, "notes/a.md", "local edit")
    write(target, "local-only.md", "mine")
    before = {k: v for k, v in tree(target).items()}
    real, calls = os.replace, []

    def flaky(a, b, *x, **k):
        if str(b).startswith(target) and os.sep + "_pre-restore" + os.sep not in str(b):
            calls.append(b)
            if len(calls) == 3:
                raise OSError(28, "No space left on device")
        return real(a, b, *x, **k)

    monkeypatch.setattr(os, "replace", flaky)
    e = code(lambda: backup.apply_restore(dest, VID, snap, target, now=T1))
    monkeypatch.undo()
    assert e.code == "RESTORE_FAILED" and len(calls) >= 3
    after = {k: v for k, v in tree(target).items() if not k.startswith("_pre-restore") and k != backup.LOCK_NAME}
    assert after == {k: v for k, v in before.items() if k != backup.LOCK_NAME}
    assert not [n for n in os.listdir(target) if n.startswith(backup.STAGING)]
    assert not os.path.exists(os.path.join(target, "_ingest"))  # directories created for new files are removed too


def craft(dest, files, name="crafted"):
    import json

    entries = []
    for path, data in files.items():
        dest.put(f"{VID}/objects/{backup.sha256(data)}", data)
        entries.append({"path": path, "size": len(data), "sha256": backup.sha256(data)})
    dest.put(f"{VID}/snapshots/{name}.json", json.dumps({"version": 1, "vault_id": VID, "created": T0, "files": entries, "excluded": []}).encode())
    return name


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlinked_pre_restore_never_writes_outside_the_vault(src, dest, snap, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    target = tmp_path / "vault"
    write(str(target), "anatomy/anatomy.md", "types")
    write(str(target), "notes/a.md", "local edit")
    os.symlink(outside, target / backup.PRE_RESTORE)
    assert code(lambda: backup.apply_restore(dest, VID, snap, str(target), now=T1)).code == "UNSAFE_PATH"
    assert os.listdir(outside) == []
    assert read(str(target), "notes/a.md") == b"local edit"


def test_same_second_restores_keep_every_pre_restore_copy(src, dest, snap, tmp_path):
    target = str(tmp_path / "vault")
    write(target, "anatomy/anatomy.md", "types")
    write(target, "notes/a.md", "first edit")
    r1 = backup.apply_restore(dest, VID, snap, target, now=T1)
    write(target, "notes/a.md", "second edit")
    r2 = backup.apply_restore(dest, VID, snap, target, now=T1)
    assert r1["pre_restore"] != r2["pre_restore"]
    assert read(target, f"{r1['pre_restore']}/notes/a.md") == b"first edit"
    assert read(target, f"{r2['pre_restore']}/notes/a.md") == b"second edit"


@pytest.mark.parametrize("size", [True, False, -1, 1.5, "3", None])
def test_manifest_size_must_be_a_non_negative_integer(src, dest, tmp_path, size):
    import json

    dest.put(f"{VID}/snapshots/s.json", json.dumps({"version": 1, "vault_id": VID, "created": T0, "files": [{"path": "a.md", "size": size, "sha256": "0" * 64}], "excluded": []}).encode())
    assert code(lambda: backup.read_snapshot(dest, VID, "s")).code == "INVALID_SNAPSHOT"


def test_every_duplicate_entry_size_is_checked(src, dest, tmp_path):
    import json

    data = b"same bytes"
    h = backup.sha256(data)
    dest.put(f"{VID}/objects/{h}", data)
    files = [{"path": "a.md", "size": len(data), "sha256": h}, {"path": "b.md", "size": len(data) + 5, "sha256": h}]
    dest.put(f"{VID}/snapshots/s.json", json.dumps({"version": 1, "vault_id": VID, "created": T0, "files": files, "excluded": []}).encode())
    target = str(tmp_path / "new")
    assert code(lambda: backup.apply_restore(dest, VID, "s", target, now=T1)).code in ("INVALID_SNAPSHOT", "HASH_MISMATCH")
    assert not os.path.exists(os.path.join(target, "b.md")) and not os.path.exists(os.path.join(target, "a.md"))


@pytest.mark.parametrize("bad", [".git/hooks/pre-commit", ".git/config", "node_modules/x.js", "_pre-restore/t/a.md", ".gilberto-backup.lock", ".gilberto-backup-state.json", "notes/.gilberto-backup.lock", ".gilberto-restore-staging-x/a", ".cache/x", ".Git/config", ".GIT/hooks/x", ".git./hooks/x", ".git /config", "Node_Modules/x.js", "notes/.GILBERTO-BACKUP.LOCK", ".git::$INDEX_ALLOCATION/config", ".git:x/config", "GIT~1/config", "git~2/hooks/x", "NODE_M~1/x.js", "notes/GILBER~1.LOC"])
def test_restore_refuses_excluded_and_reserved_paths(src, dest, tmp_path, bad):
    name = craft(dest, {bad: b"payload"})
    target = str(tmp_path / "new")
    assert code(lambda: backup.apply_restore(dest, VID, name, target, now=T1)).code == "UNSAFE_PATH"
    assert not os.path.exists(os.path.join(target, ".git"))
    assert not os.path.exists(os.path.join(target, bad)) or read(target, bad) != b"payload"  # the live lock file may exist, never with the payload


def test_colon_in_a_legit_filename_roundtrips(src, dest, tmp_path):
    write(src, "notes/Meeting 10:30.md", "m")
    r = backup.apply_restore(dest, VID, backup.run(src, dest, VID, now=T0)["snapshot"], str(tmp_path / "new"), now=T1)
    assert "notes/Meeting 10:30.md" in r["restored"]


def test_walk_vault_excludes_what_restore_refuses(tmp_path):
    root = str(tmp_path / "v")
    write(root, "GIT~1/config", "x")
    write(root, "notes/a.md", "a")
    files, excluded = backup.walk_vault(root)
    assert files == ["notes/a.md"] and [e["path"] for e in excluded] == ["GIT~1"]
