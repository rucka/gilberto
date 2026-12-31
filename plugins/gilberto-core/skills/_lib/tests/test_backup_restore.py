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


@pytest.fixture(autouse=True)
def isolated_recovery_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))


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
    real, calls = (backup._replace_posix if os.name != "nt" else os.replace), []

    def flaky(a, b, *x, **k):
        if str(b).startswith(target) and os.sep + "_pre-restore" + os.sep not in str(b):
            calls.append(b)
            if len(calls) == 3:
                raise OSError(28, "No space left on device")
        return real(a, b, *x, **k)

    monkeypatch.setattr(backup if os.name != "nt" else os, "_replace_posix" if os.name != "nt" else "replace", flaky)
    e = code(lambda: backup.apply_restore(dest, VID, snap, target, now=T1))
    monkeypatch.undo()
    assert e.code == "RESTORE_FAILED" and len(calls) >= 3
    after = {k: v for k, v in tree(target).items() if not k.startswith("_pre-restore") and k != backup.LOCK_NAME and k != os.path.basename(backup._journal_path(target))}
    assert after == {k: v for k, v in before.items() if k != backup.LOCK_NAME}
    assert not [n for n in os.listdir(target) if n.startswith(backup.STAGING) and n != os.path.basename(backup._journal_path(target))]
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
def test_recover_interrupted_restore_before_new_attempt(src, dest, snap, monkeypatch):
    write(src, 'notes/a.md', 'original')
    real_replace = os.replace
    original_rollback = backup._rollback
    def crash(stage, target):
        if 'notes/a.md' in target and backup.STAGING in stage:
            real_replace(stage, target)
            raise KeyboardInterrupt()
        return real_replace(stage, target)
    monkeypatch.setattr(os, 'replace', crash)
    monkeypatch.setattr(backup, '_rollback', lambda *args: (_ for _ in ()).throw(OSError('rollback failed')))
    with pytest.raises(BaseException):
        backup.apply_restore(dest, VID, snap, src, now=T1)
    monkeypatch.setattr(os, "replace", real_replace)
    monkeypatch.setattr(backup, "_rollback", original_rollback)
    backup.recover_restore(src)
    assert read(src, 'notes/a.md') == b'original'


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='requires POSIX fork')
def test_recovery_after_process_dies_during_apply(src, dest, snap):
    write(src, 'notes/a.md', 'original')
    pid = os.fork()
    if pid == 0:
        real_replace = backup._replace_posix
        def terminate(stage, target, *args):
            real_replace(stage, target, *args)
            if 'notes/a.md' in target and backup.STAGING in stage:
                os._exit(73)
        backup._replace_posix = terminate
        backup.apply_restore(dest, VID, snap, src, now=T1)
        os._exit(1)
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 73
    backup.recover_restore(src)
    assert read(src, 'notes/a.md') == b'original'


def test_recovery_rejects_journal_saved_file_outside_pre_restore(src):
    import json
    journal = backup._journal_path(src)
    backup._write_journal(src, [{'path': 'notes/a.md', 'saved': 'notes/dup.md'}])
    assert code(lambda: backup.recover_restore(src)).code == 'UNSAFE_PATH'
    assert os.path.exists(journal)


def test_recovery_refuses_symlinked_journal(src, tmp_path):
    outside = tmp_path / 'outside.json'
    outside.write_text('[]')
    os.symlink(outside, backup._journal_path(src))
    assert code(lambda: backup.recover_restore(src)).code == 'UNSAFE_PATH'


def test_forged_journal_cannot_delete_existing_file(src):
    import json
    journal = backup._journal_path(src)
    with open(journal, 'w') as f:
        json.dump([{'path': 'notes/a.md', 'saved': None}], f)
    with pytest.raises(MechanicError):
        backup.recover_restore(src)
    assert read(src, 'notes/a.md') == b'alpha'


def test_recovery_rejects_corrupted_pre_restore_copy(src):
    write(src, '_pre-restore/copy/notes/a.md', 'original')
    backup._write_journal(src, [{'path': 'notes/a.md', 'saved': '_pre-restore/copy/notes/a.md', 'saved_sha256': backup.sha256(b'original')}])
    write(src, '_pre-restore/copy/notes/a.md', 'corrupt')
    before = read(src, 'notes/a.md')
    with pytest.raises(MechanicError):
        backup.recover_restore(src)
    assert read(src, 'notes/a.md') == before
    assert os.path.exists(backup._journal_path(src))


def test_interrupted_rollback_keeps_destination_and_journal(src, monkeypatch):
    write(src, '_pre-restore/copy/notes/a.md', 'original')
    backup._write_journal(src, [{'path': 'notes/a.md', 'saved': '_pre-restore/copy/notes/a.md', 'saved_sha256': backup.sha256(b'original')}])
    real_replace = os.replace
    def fail(source, target, **kwargs):
        if '.restore-rollback-' in source:
            raise OSError('injected')
        return real_replace(source, target, **kwargs)
    monkeypatch.setattr(os, 'replace', fail)
    assert code(lambda: backup.recover_restore(src)).code == 'RESTORE_ROLLBACK_FAILED'
    assert read(src, 'notes/a.md') == b'alpha'
    assert os.path.exists(backup._journal_path(src))
    monkeypatch.setattr(os, 'replace', real_replace)
    backup.recover_restore(src)
    assert read(src, 'notes/a.md') == b'original'


def test_copy_changed_between_verification_and_rollback_is_refused(src, monkeypatch):
    write(src, '_pre-restore/copy/notes/a.md', 'original')
    backup._write_journal(src, [{'path': 'notes/a.md', 'saved': '_pre-restore/copy/notes/a.md', 'saved_sha256': backup.sha256(b'original')}])
    original_rollback = backup._rollback
    def corrupt_before_copy(done, made):
        write(src, '_pre-restore/copy/notes/a.md', 'changed')
        return original_rollback(done, made)
    monkeypatch.setattr(backup, '_rollback', corrupt_before_copy)
    assert code(lambda: backup.recover_restore(src)).code == 'RESTORE_ROLLBACK_FAILED'
    assert read(src, 'notes/a.md') == b'alpha'
    assert os.path.exists(backup._journal_path(src))


def test_restore_rechecks_parent_after_staging_before_replace(src, dest, snap, tmp_path, monkeypatch):
    target = str(tmp_path / 'vault')
    outside = tmp_path / 'outside'
    outside.mkdir()
    write(target, 'anatomy/anatomy.md', 'types')
    write(target, 'notes/a.md', 'local')
    real_fsync = os.fsync
    changed = False
    def swap(fd):
        nonlocal changed
        result = real_fsync(fd)
        link = os.path.join(target, 'notes')
        if not changed and os.path.exists(backup._journal_path(target)) and os.path.isdir(link) and not os.path.islink(link):
            os.rename(link, link + '-original')
            os.symlink(outside, link)
            changed = True
        return result
    monkeypatch.setattr(os, 'fsync', swap)
    with pytest.raises(MechanicError):
        backup.apply_restore(dest, VID, snap, target, now=T1)
    assert changed
    assert list(outside.iterdir()) == []


def test_recovery_refuses_to_delete_new_file_created_after_crash(src):
    backup._write_journal(src, [{'path': 'notes/new.md', 'saved': None}])
    write(src, 'notes/new.md', 'user data')
    assert code(lambda: backup.recover_restore(src)).code == 'RESTORE_RECOVERY_CONFLICT'
    assert read(src, 'notes/new.md') == b'user data'
    assert os.path.exists(backup._journal_path(src))


def test_recovery_preserves_edits_after_crash(src):
    write(src, '_pre-restore/copy/notes/a.md', 'original')
    backup._write_journal(src, [{'path': 'notes/a.md', 'saved': '_pre-restore/copy/notes/a.md', 'saved_sha256': backup.sha256(b'original'), 'applied_sha256': backup.sha256(b'restored')}])
    write(src, 'notes/a.md', 'new user edit')
    assert code(lambda: backup.recover_restore(src)).code == 'RESTORE_RECOVERY_CONFLICT'
    assert read(src, 'notes/a.md') == b'new user edit'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX dirfd test')
def test_secure_unlink_refuses_symlinked_ancestor(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    victim = outside / 'user.md'
    victim.write_text('safe')
    link = tmp_path / 'link'
    link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        backup._secure_unlink(str(link / 'user.md'))
    assert victim.read_text() == 'safe'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permission test')
def test_recovery_rejects_world_writable_key_directory(src, tmp_path):
    key_dir = tmp_path / '.gilberto' / 'restore-keys'
    key_dir.mkdir(parents=True, mode=0o700)
    key_dir.chmod(0o777)
    assert code(lambda: backup._write_journal(src, [])).code == 'RESTORE_JOURNAL_INVALID'
    assert not os.path.exists(backup._journal_path(src))


@pytest.mark.skipif(os.name == 'nt', reason='POSIX dirfd test')
def test_rollback_copy_cannot_escape_swapped_parent(src, tmp_path, monkeypatch):
    write(src, '_pre-restore/copy/notes/a.md', 'original')
    outside = tmp_path / 'outside'
    outside.mkdir()
    real_replace = os.replace
    def swap(source, target, **kwargs):
        if 'dst_dir_fd' in kwargs:
            os.rename(os.path.join(src, 'notes'), os.path.join(src, 'notes-old'))
            os.symlink(outside, os.path.join(src, 'notes'))
        return real_replace(source, target, **kwargs)
    monkeypatch.setattr(os, 'replace', swap)
    with pytest.raises(OSError):
        backup._rollback_copy_posix(os.path.join(src, 'notes/a.md'), os.path.join(src, '_pre-restore/copy/notes/a.md'), backup.sha256(b'original'))
    assert list(outside.iterdir()) == []
    assert read(src, 'notes-old/a.md') == b'original'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX mode test')
def test_rollback_preserves_saved_file_mode(src):
    saved = os.path.join(src, '_pre-restore/copy/notes/a.md')
    write(src, '_pre-restore/copy/notes/a.md', 'original')
    os.chmod(saved, 0o751)
    backup._write_journal(src, [{'path': 'notes/a.md', 'saved': '_pre-restore/copy/notes/a.md', 'saved_sha256': backup.sha256(b'original')}])
    backup.recover_restore(src)
    assert os.stat(os.path.join(src, 'notes/a.md')).st_mode & 0o777 == 0o751


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permission test')
def test_recovery_rejects_writable_key_parent(src, tmp_path):
    parent = tmp_path / '.gilberto'
    parent.mkdir(mode=0o700)
    parent.chmod(0o777)
    assert code(lambda: backup._write_journal(src, [])).code == 'RESTORE_JOURNAL_INVALID'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX dirfd test')
def test_apply_replace_cannot_escape_swapped_parent(src, tmp_path, monkeypatch):
    write(src, '.gilberto-restore-staging-test/a.md', 'restored')
    outside = tmp_path / 'outside'
    outside.mkdir()
    real_replace = os.replace
    def swap(source, target, **kwargs):
        if 'dst_dir_fd' in kwargs:
            os.rename(os.path.join(src, 'notes'), os.path.join(src, 'notes-old'))
            os.symlink(outside, os.path.join(src, 'notes'))
        return real_replace(source, target, **kwargs)
    monkeypatch.setattr(os, 'replace', swap)
    with pytest.raises(OSError):
        backup._replace_posix(os.path.join(src, '.gilberto-restore-staging-test/a.md'), os.path.join(src, 'notes/a.md'))
    assert list(outside.iterdir()) == []


@pytest.mark.skipif(os.name == 'nt', reason='POSIX dirfd test')
def test_apply_rejects_staging_bytes_changed_before_replace(src, tmp_path, monkeypatch):
    write(src, '.gilberto-restore-staging-test/a.md', 'verified')
    real_replace = os.replace
    def corrupt(source, target, **kwargs):
        if 'src_dir_fd' in kwargs:
            fd = os.open(source, os.O_WRONLY | os.O_TRUNC, dir_fd=kwargs['src_dir_fd'])
            os.write(fd, b'changed')
            os.close(fd)
        return real_replace(source, target, **kwargs)
    monkeypatch.setattr(os, 'replace', corrupt)
    with pytest.raises(OSError):
        backup._replace_posix(os.path.join(src, '.gilberto-restore-staging-test/a.md'), os.path.join(src, 'notes/a.md'), backup.sha256(b'verified'))


def test_recovery_refuses_symlinked_key(src, tmp_path):
    backup._write_journal(src, [])
    key_dir = tmp_path / '.gilberto' / 'restore-keys'
    key = next(key_dir.iterdir())
    key.unlink()
    outside = tmp_path / 'outside-key'
    outside.write_bytes(b'x' * 32)
    key.symlink_to(outside)
    assert code(lambda: backup.recover_restore(src)).code == 'UNSAFE_PATH'
    assert os.path.exists(backup._journal_path(src))


@pytest.mark.skipif(os.name == 'nt', reason='POSIX no-follow test')
def test_recovery_refuses_key_swapped_to_symlink_at_open(src, tmp_path, monkeypatch):
    backup._write_journal(src, [])
    key_dir = tmp_path / '.gilberto' / 'restore-keys'
    key = next(key_dir.iterdir())
    outside = tmp_path / 'outside-key'
    outside.write_bytes(b'x' * 32)
    real_open = os.open
    swapped = False
    def swap(path, flags, *args, **kwargs):
        nonlocal swapped
        if path == key.name and 'dir_fd' in kwargs:
            key.unlink()
            key.symlink_to(outside)
            swapped = True
        return real_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, 'open', swap)
    with pytest.raises((MechanicError, OSError)):
        backup.recover_restore(src)
    assert swapped
    assert os.path.exists(backup._journal_path(src))


def test_failed_new_file_apply_preserves_concurrent_file(src, dest, snap, tmp_path, monkeypatch):
    target = str(tmp_path / 'vault')
    write(target, 'anatomy/anatomy.md', 'types')
    real = backup._replace_posix
    def collide(source, destination, *args):
        if destination.endswith('notes/a.md'):
            with open(destination, 'wb') as f:
                f.write(b'concurrent user file')
            raise FileExistsError('concurrent creation')
        return real(source, destination, *args)
    monkeypatch.setattr(backup, '_replace_posix', collide)
    with pytest.raises(MechanicError):
        backup.apply_restore(dest, VID, snap, target, now=T1)
    assert read(target, 'notes/a.md') == b'concurrent user file'


def test_preview_and_apply_require_explicit_recovery_first(src, dest, snap):
    backup._write_journal(src, [])
    assert code(lambda: backup.plan_restore(dest, VID, snap, src)).code == 'RESTORE_RECOVERY_REQUIRED'
    assert code(lambda: backup.apply_restore(dest, VID, snap, src, now=T1)).code == 'RESTORE_RECOVERY_REQUIRED'
    assert os.path.exists(backup._journal_path(src))


def test_uncertain_replace_failure_retains_recovery_journal(src, dest, snap, tmp_path, monkeypatch):
    target = str(tmp_path / 'vault')
    write(target, 'anatomy/anatomy.md', 'types')
    write(target, 'notes/a.md', 'original before restore')
    real = backup._replace_posix
    def fail_after_replace(source, destination, *args):
        real(source, destination, *args)
        if destination.endswith('notes/a.md'):
            raise OSError('failure after replace')
    monkeypatch.setattr(backup, '_replace_posix', fail_after_replace)
    with pytest.raises(MechanicError):
        backup.apply_restore(dest, VID, snap, target, now=T1)
    assert os.path.exists(backup._journal_path(target))
    monkeypatch.setattr(backup, '_replace_posix', real)
    backup.recover_restore(target)
    assert read(target, 'notes/a.md') == b'original before restore'


def test_restore_rejects_target_changed_after_preview(src, dest, snap, tmp_path):
    target = str(tmp_path / 'vault')
    write(target, 'anatomy/anatomy.md', 'types')
    token = backup.restore_plan_token(dest, VID, snap, target)
    write(target, 'notes/a.md', 'new user data')
    assert code(lambda: backup.apply_restore(dest, VID, snap, target, now=T1, expected_plan=token)).code == 'RESTORE_PLAN_CHANGED'
    assert read(target, 'notes/a.md') == b'new user data'


def test_new_file_conflict_is_actionable_then_recovery_resumes(src, tmp_path):
    backup._write_journal(src, [{'path': 'notes/new.md', 'saved': None}])
    write(src, 'notes/new.md', 'user data')
    err = code(lambda: backup.recover_restore(src))
    assert err.code == 'RESTORE_RECOVERY_CONFLICT'
    assert err.extra['path'] == os.path.join(src, 'notes/new.md')
    assert 'outside the vault' in err.extra['reason']
    kept = tmp_path / 'kept.md'
    os.rename(err.extra['path'], kept)
    backup.recover_restore(src)
    assert kept.read_text() == 'user data'
    assert not os.path.exists(backup._journal_path(src))


@pytest.mark.parametrize("change", ["manifest", "staged-copy"])
def test_restore_rechecks_before_first_placement(dest, snap, tmp_path, monkeypatch, change):
    target = str(tmp_path / "fresh")
    token = backup.restore_plan_token(dest, VID, snap, target)
    stage = backup._stage

    def change_after_download(transport, vault_id, items, directory):
        stage(transport, vault_id, items, directory)
        if change == "manifest":
            key = f"{VID}/snapshots/{snap}.json"
            dest.put(key, dest.get(key) + b"\n")
        else:
            write(directory, "notes/dup.md", "wrong")

    monkeypatch.setattr(backup, "_stage", change_after_download)
    monkeypatch.setattr(backup, "_write_journal", lambda *a, **kw: pytest.fail("began applying files"))
    error = code(lambda: backup.apply_restore(dest, VID, snap, target, expected_plan=token))
    assert error.code == ("RESTORE_PLAN_CHANGED" if change == "manifest" else "HASH_MISMATCH")
    assert set(tree(target)) <= {backup.LOCK_NAME}


def test_restore_rejects_edit_during_staging(src, dest, snap, tmp_path, monkeypatch):
    target = str(tmp_path / 'vault')
    write(target, 'anatomy/anatomy.md', 'types')
    write(target, 'notes/a.md', 'before')
    token = backup.restore_plan_token(dest, VID, snap, target)
    original_stage = backup._stage
    def edit_during_stage(*args):
        original_stage(*args)
        write(target, 'notes/a.md', 'new user edit')
    monkeypatch.setattr(backup, '_stage', edit_during_stage)
    assert code(lambda: backup.apply_restore(dest, VID, snap, target, now=T1, expected_plan=token)).code == 'RESTORE_PLAN_CHANGED'
    assert read(target, 'notes/a.md') == b'new user edit'


def test_legacy_recovery_preserves_files_and_unidentified_staging(src):
    write(src, backup.STAGING + "x/notes/deep/n.md", "s")
    write(src, "deep/dir/n.md", "restored")
    backup._write_journal(src, [{"path": "deep/dir/n.md", "saved": None, "applied_sha256": backup.sha256(b"restored")}])
    assert code(lambda: backup.recover_restore(src)).code == "RESTORE_RECOVERY_CONFLICT"
    assert read(src, "deep/dir/n.md") == b"restored"
    assert read(src, backup.STAGING + "x/notes/deep/n.md") == b"s"
    assert os.path.exists(backup._journal_path(src))


def test_legacy_recovery_preserves_unidentified_staging(src, dest, snap, tmp_path):
    target = str(tmp_path / "vault")
    write(target, backup.STAGING + "x/a", "s")
    backup._write_journal(target, [])
    assert code(lambda: backup.recover_restore(target)).code == "RESTORE_RECOVERY_CONFLICT"
    assert read(target, backup.STAGING + "x/a") == b"s"
    assert os.path.exists(backup._journal_path(target))


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink")
def test_vault_under_symlinked_ancestor_is_typed_or_previewed(src, dest, snap, tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real, target_is_directory=True)
    target = str(tmp_path / "link" / "vault")
    write(target, "anatomy/anatomy.md", "types")
    try:
        backup.restore_plan_token(dest, VID, snap, target)
    except MechanicError as e:
        assert e.code == "UNSAFE_PATH"


def test_recovery_preserves_unrelated_staging(src):
    write(src, backup.STAGING + 'owned/a', 'owned')
    write(src, backup.STAGING + 'other/user.txt', 'user')
    backup._write_journal(src, [], stage=backup.STAGING + 'owned')
    backup.recover_restore(src)
    assert read(src, backup.STAGING + 'other/user.txt') == b'user'
    assert [v for k, v in tree(src).items() if k.startswith(backup.PRE_RESTORE + '/') and k.endswith('staging/a')] == [b'owned']


def test_recovery_quarantines_identical_new_file(src):
    write(src, 'notes/new.md', 'same')
    backup._write_journal(src, [{'path': 'notes/new.md', 'saved': None, 'applied_sha256': backup.sha256(b'same')}])
    backup.recover_restore(src)
    assert not os.path.exists(os.path.join(src, 'notes/new.md'))
    assert [v for k, v in tree(src).items() if k.endswith('restored/notes/new.md')] == [b'same']


def test_recovery_refuses_replaced_staging_directory(src):
    name = backup.STAGING + 'owned'
    write(src, name + '/a', 'original')
    backup._write_journal(src, [], stage=name)
    os.rename(os.path.join(src, name), os.path.join(src, name + '-old'))
    write(src, name + '/user', 'preserve')
    assert code(lambda: backup.recover_restore(src)).code == 'RESTORE_RECOVERY_CONFLICT'
    assert read(src, name + '/user') == b'preserve'
    assert os.path.exists(backup._journal_path(src))


def test_recovery_preserves_user_files_added_to_original_staging(src):
    name = backup.STAGING + 'owned'
    write(src, name + '/original', 'ours')
    backup._write_journal(src, [], stage=name)
    write(src, name + '/user', 'preserve')
    backup.recover_restore(src)
    assert sorted(v for k, v in tree(src).items() if '/staging/' in k) == [b'ours', b'preserve']
    assert not os.path.exists(os.path.join(src, name))


def _crash_after(dest, snap, target, count):
    pid = os.fork()
    if pid == 0:
        real, seen = backup._replace_posix, []
        def terminate(*args):
            real(*args)
            seen.append(1)
            if len(seen) == count:
                os._exit(73)
        backup._replace_posix = terminate
        backup.apply_restore(dest, VID, snap, target, now=T1)
        os._exit(1)
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 73


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='requires POSIX fork')
def test_f25_fresh_target_crash_recovers_in_one_run_without_deleting(src, dest, snap, tmp_path):
    target = str(tmp_path / 'fresh')
    _crash_after(dest, snap, target, 3)
    backup.recover_restore(target)
    assert not os.path.exists(backup._journal_path(target))
    kept = {k: v for k, v in tree(target).items() if k.startswith(backup.PRE_RESTORE + '/')}
    assert sorted(v for v in kept.values()) and len(kept) == 4
    assert not any(k.startswith(backup.STAGING) for k in tree(target))
    assert not any(n.startswith(backup.STAGING) for n in os.listdir(target))
    assert not [k for k in tree(target) if not k.startswith(backup.PRE_RESTORE + '/') and k != backup.LOCK_NAME]
    assert backup.plan_restore(dest, VID, snap, target)['new']


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='requires POSIX fork')
def test_f30_recovery_keeps_preexisting_empty_user_directories(src, dest, snap, tmp_path):
    target = str(tmp_path / 'vault')
    write(target, 'anatomy/anatomy.md', 'types')
    os.makedirs(os.path.join(target, 'notes', 'drafts'))
    _crash_after(dest, snap, target, 1)
    backup.recover_restore(target)
    assert os.path.isdir(os.path.join(target, 'notes', 'drafts'))


@pytest.mark.skipif(os.name == 'nt', reason='POSIX symlink')
def test_f29_home_under_symlinked_ancestor_is_typed(src, dest, snap, tmp_path, monkeypatch):
    real = tmp_path / 'realhome'
    real.mkdir()
    (tmp_path / 'linkhome').symlink_to(real, target_is_directory=True)
    monkeypatch.setenv('HOME', str(tmp_path / 'linkhome' / 'h'))
    (real / 'h').mkdir()
    err = code(lambda: backup.apply_restore(dest, VID, snap, str(tmp_path / 'fresh'), now=T1))
    assert err.code == 'UNSAFE_PATH'


def test_recovery_preserves_directory_created_by_user_after_crash(src):
    backup._write_journal(src, [{'path': 'newdir/file.md', 'saved': None}])
    os.mkdir(os.path.join(src, 'newdir'))
    backup.recover_restore(src)
    assert os.path.isdir(os.path.join(src, 'newdir'))
