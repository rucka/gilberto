import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SKILL = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("backup_script", SKILL / "script.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)

from _lib import backup, backup_config, backup_schedule  # noqa: E402
from _lib.connector import ConnectorError  # noqa: E402


def write(root, rel, data="x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    write(str(root), "anatomy/anatomy.md", "types")
    write(str(root), "_ingest/pending.pdf", b"%PDF")
    write(str(root), "notes/a.md", "alpha")
    return str(root)


@pytest.fixture
def cli(capsys, vault):
    def go(*argv, env=None, root=vault):
        capsys.readouterr()
        e = {"GILBERTO_ROOT": root, "HOME": str(Path(vault).parent), **(env or {})}
        code = script.main(list(argv), e)
        out = capsys.readouterr()
        return code, json.loads(out.out)

    return go


@pytest.fixture
def dest(tmp_path):
    return str(tmp_path / "Dropbox" / "gilberto")


def test_configure_probes_saves_and_holds_no_secret(cli, vault, dest):
    code, out = cli("configure", "--kind", "local", "--target", dest)
    assert code == 0 and out["status"] == "ok" and out["destination"] == "local-gilberto"
    assert os.path.isfile(os.path.join(dest, "gilberto-backup", ".probe"))
    cfg = backup_config.load(vault)
    assert cfg["destinations"][0]["target"] == dest and len(cfg["vault_id"]) == 32
    text = open(backup_config.path(vault)).read()
    assert "token" not in text.lower()


def test_configure_bad_probe_saves_nothing(cli, vault, tmp_path):
    f = tmp_path / "afile"
    f.write_text("x")
    code, out = cli("configure", "--kind", "local", "--target", str(f / "sub"))
    assert code == 1 and out["errors"][0]["code"] == "provider"
    assert not os.path.exists(backup_config.path(vault))


def test_configure_rejects_secret_and_unknown_kind(cli, vault):
    assert cli("configure", "--kind", "dropbox", "--target", "sk-" + "a" * 40)[1]["errors"][0]["code"] in ("SECRET_IN_CONFIG", "INVALID_DESTINATION")
    assert cli("configure", "--kind", "ftp", "--target", "x")[1]["errors"][0]["code"] == "INVALID_DESTINATION"
    assert not os.path.exists(backup_config.path(vault))


def test_run_is_incremental_and_status_lists_snapshots(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    code, first = cli("run")
    assert code == 0 and first["results"][0]["uploaded"] == 4
    code, second = cli("run")
    assert second["results"][0]["uploaded"] == 0 and second["results"][0]["reused"] == 4
    code, st = cli("status")
    d = st["destinations"][0]
    assert d["last"]["status"] == "ok" and d["snapshots"]["count"] == 2 and st["cadence"] is None
    code, ls = cli("list")
    assert len(ls["destinations"][0]["names"]) == 2


def test_status_empty(cli, vault):
    code, out = cli("status")
    assert code == 0 and out["destinations"] == [] and out["cadence"] is None


def test_failed_run_records_typed_error_and_keeps_previous_latest(cli, vault, dest, monkeypatch):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    t = backup.LocalTransport(os.path.join(dest, "gilberto-backup"))
    first = backup.latest(t, backup_config.load(vault)["vault_id"])
    write(vault, "notes/b.md", "beta")

    class Down(backup.LocalTransport):
        def put(self, key, data):
            raise ConnectorError("provider", reason="down")

    monkeypatch.setattr(script, "transport_for", lambda d, e: Down(os.path.join(dest, "gilberto-backup")))
    code, out = cli("run")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_FAILED"
    monkeypatch.undo()
    st = cli("status")[1]["destinations"][0]
    assert st["last"]["status"] == "error" and st["last"]["error"] == "provider"
    assert backup.latest(t, backup_config.load(vault)["vault_id"]) == first


def test_run_includes_ingest_and_discloses_sensitive_exclusions(cli, vault, dest):
    write(vault, "_secrets/k.env", "T=1")
    cli("configure", "--kind", "local", "--target", dest)
    out = cli("run")[1]["results"][0]
    assert out["sensitive_excluded"] == ["_secrets/k.env"]
    snap = backup.read_snapshot(backup.LocalTransport(os.path.join(dest, "gilberto-backup")), backup_config.load(vault)["vault_id"], out["snapshot"])
    assert "_ingest/pending.pdf" in [f["path"] for f in snap["files"]]
    out2 = cli("run", "--include-sensitive")[1]["results"][0]
    assert out2["sensitive_excluded"] == []


def test_state_and_lock_files_are_not_backed_up(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    out = cli("run")[1]["results"][0]
    assert out["uploaded"] == 0 and out["files"] == 4


def test_preview_then_confirm_restore_on_fresh_machine(cli, vault, dest, tmp_path):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    fresh = str(tmp_path / "fresh")
    code, prev = cli("restore", "--kind", "local", "--target", dest, "--into", fresh)
    assert code == 0 and prev["status"] == "preview" and sorted(prev["new"]) == ["_ingest/pending.pdf", "anatomy/anatomy.md", "anatomy/integrations/backup.md", "notes/a.md"]
    assert not os.path.exists(fresh)
    code, done = cli("restore", "--kind", "local", "--target", dest, "--into", fresh, "--snapshot", prev["snapshot"], "--plan-token", prev["plan_token"], "--confirm")
    assert code == 0 and done["status"] == "restored"
    assert open(os.path.join(fresh, "_ingest/pending.pdf"), "rb").read() == b"%PDF"
    assert open(os.path.join(fresh, "notes/a.md")).read() == "alpha"


def test_restore_declined_by_not_confirming_writes_nothing(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    write(vault, "notes/a.md", "local edit")
    before = open(os.path.join(vault, "notes/a.md")).read()
    code, prev = cli("restore")
    assert prev["overwrite"] == ["notes/a.md"] and open(os.path.join(vault, "notes/a.md")).read() == before
    assert not os.path.exists(os.path.join(vault, "_pre-restore"))


def test_restore_confirmed_in_place_copies_aside(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    write(vault, "notes/a.md", "local edit")
    write(vault, "notes/mine.md", "mine")
    prev = cli("restore")[1]
    code, done = cli("restore", "--snapshot", prev["snapshot"], "--plan-token", prev["plan_token"], "--confirm")
    assert code == 0 and done["overwritten"] == ["notes/a.md"] and done["local_only"] == ["notes/mine.md"]
    assert open(os.path.join(vault, "notes/a.md")).read() == "alpha"
    assert open(os.path.join(vault, "notes/mine.md")).read() == "mine"
    assert open(os.path.join(vault, done["pre_restore"], "notes/a.md")).read() == "local edit"


def test_restore_refuses_non_vault_non_empty_target(cli, dest, tmp_path):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    other = tmp_path / "docs"
    other.mkdir()
    (other / "mine.txt").write_text("x")
    code, out = cli("restore", "--kind", "local", "--target", dest, "--into", str(other), "--snapshot", "x", "--plan-token", "0" * 64, "--confirm")
    assert code == 1 and out["errors"][0]["code"] == "RESTORE_TARGET_REFUSED"


def test_restore_needs_vault_id_when_destination_holds_several(cli, vault, dest, tmp_path):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    t = backup.LocalTransport(os.path.join(dest, "gilberto-backup"))
    backup.run(vault, t, "other-vault", now="2026-12-16T10:00:00Z")
    code, out = cli("restore", "--kind", "local", "--target", dest, "--into", str(tmp_path / "f"))
    assert out["errors"][0]["code"] == "VAULT_ID_REQUIRED" and len(out["errors"][0]["found"]) == 2


def test_missing_connector_is_a_typed_provider_error(cli, vault, tmp_path, monkeypatch):
    monkeypatch.setattr(script, "HERE", str(tmp_path / "nowhere"))
    code, out = cli("configure", "--kind", "dropbox", "--target", "work", env={"HOME": str(tmp_path / "nohome")})
    assert code == 1 and out["errors"][0]["code"] == "provider" and "connector-dropbox" in out["errors"][0]["reason"]
    assert not os.path.exists(backup_config.path(vault))


@pytest.mark.parametrize("kind", ["dropbox", "google", "internxt"])
def test_provider_destination_without_registered_profile_is_auth(cli, vault, tmp_path, kind):
    target = "default" if kind == "internxt" else "work"
    code, out = cli("configure", "--kind", kind, "--target", target, env={"HOME": str(tmp_path / "nohome")})
    assert code == 1 and out["errors"][0]["code"] == "auth"
    assert not os.path.exists(backup_config.path(vault))


def test_unattended_cloud_run_without_opt_in_is_skipped_with_pending_task(cli, vault, monkeypatch):
    backup_config.add(vault, {"name": "dbx", "kind": "dropbox", "target": "work"})
    monkeypatch.setattr(script, "transport_for", lambda d, e: pytest.fail("no external call without opt-in"))
    code, out = cli("run", "--unattended")
    assert code == 0 and out["status"] == "skipped" and out["results"][0]["decision"] == "pending"
    assert "pending confirmation" in open(os.path.join(vault, "journey/tasks.md")).read()


def test_unattended_cloud_run_with_opt_in_writes(cli, vault, monkeypatch, tmp_path):
    backup_config.add(vault, {"name": "dbx", "kind": "dropbox", "target": "work", "auto_write": True})
    monkeypatch.setattr(script, "transport_for", lambda d, e: backup.LocalTransport(str(tmp_path / "fake-dropbox")))
    code, out = cli("run", "--unattended")
    assert code == 0 and out["results"][0]["status"] == "ok"


def test_schedule_refuses_cloud_without_opt_in(cli, vault, monkeypatch):
    backup_config.add(vault, {"name": "dbx", "kind": "dropbox", "target": "work"})
    monkeypatch.setattr(backup_schedule, "install", lambda *a: pytest.fail("job must not be installed"))
    code, out = cli("schedule", "--time", "02:00")
    assert code == 1 and out["errors"][0]["code"] == "AUTO_WRITE_REQUIRED" and out["errors"][0]["destinations"] == ["dbx"]


def test_schedule_with_opt_in_installs_job_and_records_cadence(cli, vault, monkeypatch):
    backup_config.add(vault, {"name": "dbx", "kind": "dropbox", "target": "work"})
    seen = {}
    monkeypatch.setattr(backup_schedule, "install", lambda env, argv, h, m: seen.update(argv=argv, h=h, m=m) or {"status": "loaded"})
    code, out = cli("schedule", "--time", "02:30", "--opt-in", "dbx")
    assert code == 0 and out["job"] == {"status": "loaded"}
    assert seen["argv"][-4:] == ["run", "--root", vault, "--unattended"] and (seen["h"], seen["m"]) == (2, 30)
    cfg = backup_config.load(vault)
    assert cfg["cadence"] == "daily 02:30" and cfg["destinations"][0]["auto_write"] is True
    monkeypatch.setattr(backup_schedule, "remove", lambda env: {"status": "removed"})
    code, out = cli("unschedule")
    assert out["job"] == {"status": "removed"} and backup_config.load(vault)["cadence"] is None
    assert backup_config.load(vault)["destinations"][0]["auto_write"] is False


def test_schedule_local_needs_no_opt_in_and_bad_time_is_typed(cli, vault, dest, monkeypatch):
    cli("configure", "--kind", "local", "--target", dest)
    monkeypatch.setattr(backup_schedule, "install", lambda *a: {"status": "loaded"})
    assert cli("schedule", "--time", "03:00")[0] == 0
    assert cli("schedule", "--time", "99:00")[1]["errors"][0]["code"] == "INVALID_TIME"


def test_schedule_unknown_opt_in(cli, vault):
    backup_config.add(vault, {"name": "dbx", "kind": "dropbox", "target": "work"})
    assert cli("schedule", "--time", "02:00", "--opt-in", "zzz")[1]["errors"][0]["code"] == "INVALID_DESTINATION"


def test_connector_transport_is_resolved_from_the_plugin_dir(tmp_path):
    plug = tmp_path / "connector-dropbox" / "skills" / "utility-dropbox-backup"
    plug.mkdir(parents=True)
    (plug / "transport.py").write_text("class T(tuple):\n    verification_scope = 'remote'\ndef make(profile, env):\n    return T(('dropbox', profile))\n")
    t = script.transport_for({"kind": "dropbox", "target": "work", "name": "d"}, {"GILBERTO_CONNECTORS_DIR": str(tmp_path), "HOME": str(tmp_path)})
    assert t == ("dropbox", "work")


def test_second_run_verifies_reused_local_objects_and_status_stays_small(cli, vault, dest, monkeypatch):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    gets = []

    class Spy(backup.LocalTransport):
        def get(self, key):
            gets.append(key)
            return super().get(key)

    monkeypatch.setattr(script, "transport_for", lambda d, e: Spy(os.path.join(dest, "gilberto-backup")))
    out = cli("run")[1]["results"][0]
    assert out["uploaded"] == 0 and out["reused"] > 0 and gets
    last = cli("status")[1]["destinations"][0]["last"]
    assert set(last) == {"status", "snapshot", "at", "verification_scope"} and last["verification_scope"] == "local"


def test_confirm_without_a_pinned_snapshot_writes_nothing(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    write(vault, "notes/a.md", "local edit")
    code, out = cli("restore", "--confirm")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS" and "--snapshot" in out["errors"][0]["detail"]
    assert open(os.path.join(vault, "notes/a.md")).read() == "local edit"
    assert not os.path.exists(os.path.join(vault, "_pre-restore"))


def test_confirm_applies_the_previewed_snapshot_even_when_a_newer_one_appears(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    first = cli("run")[1]["results"][0]["snapshot"]
    write(vault, "notes/a.md", "local edit")
    prev = cli("restore")[1]
    assert prev["snapshot"] == first and f"--snapshot {first}" in prev["note"]
    cli("run")  # a newer snapshot lands between preview and confirm without changing the vault
    code, done = cli("restore", "--snapshot", prev["snapshot"], "--plan-token", prev["plan_token"], "--confirm")
    assert code == 0 and done["snapshot"] == first
    assert open(os.path.join(vault, "notes/a.md")).read() == "alpha"


@pytest.mark.parametrize("name", ["ghp_" + "a" * 36, "xoxb-" + "1" * 20, "sk-" + "a" * 40])
def test_secret_looking_destination_name_is_refused_before_normalization(cli, vault, dest, name):
    code, out = cli("configure", "--kind", "local", "--target", dest, "--name", name)
    assert code == 1 and out["errors"][0]["code"] == "SECRET_IN_CONFIG"
    assert not os.path.exists(backup_config.path(vault))
    assert not os.path.exists(os.path.join(dest, "gilberto-backup"))


def test_overlapping_run_is_skipped_and_not_recorded_as_a_failure(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    cli("run")
    before = cli("status")[1]["destinations"][0]["last"]
    with backup.lock(vault):
        code, out = cli("run")
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == ["local-gilberto"]
    assert out["results"][0]["status"] == "skipped" and out["results"][0]["reason"] == "another backup is running"
    assert cli("status")[1]["destinations"][0]["last"] == before  # last real outcome untouched


@pytest.mark.parametrize("order", [("1.1.0", "1.10.0"), ("1.10.0", "1.1.0")])
def test_newest_installed_connector_version_wins(tmp_path, order):
    for v in order:
        d = tmp_path / f"dropbox-{v}" / "skills" / "utility-dropbox-backup"
        d.mkdir(parents=True)
        (d / "transport.py").write_text(f"class T(str):\n    verification_scope = 'remote'\ndef make(profile, env):\n    return T('{v}')\n")
    t = script.transport_for({"kind": "dropbox", "target": "work", "name": "d"}, {"GILBERTO_CONNECTORS_DIR": str(tmp_path), "HOME": str(tmp_path)})
    assert t == "1.10.0"


def test_provider_folder_is_stored_and_reaches_the_connector(cli, vault, tmp_path):
    plug = tmp_path / "connector-dropbox" / "skills" / "utility-dropbox-backup"
    plug.mkdir(parents=True)
    (plug / "transport.py").write_text(
        "import os\nclass T:\n    verification_scope = 'remote'\n    def __init__(self, p, f):\n        self.p, self.f = p, f\n"
        "    def put(self, k, d):\n        open(os.path.join(os.environ['PROBE_OUT']), 'w').write(f'{self.p}|{self.f}')\n"
        "    def get(self, k):\n        return b'gilberto-backup-probe'\n"
        "def make(profile, env, folder=None):\n    return T(profile, folder)\n"
    )
    env = {"GILBERTO_CONNECTORS_DIR": str(tmp_path), "PROBE_OUT": str(tmp_path / "out.txt")}
    os.environ["PROBE_OUT"] = env["PROBE_OUT"]
    try:
        code, out = cli("configure", "--kind", "dropbox", "--target", "work", "--folder", "team-a", env=env)
    finally:
        del os.environ["PROBE_OUT"]
    assert code == 0, out
    assert open(env["PROBE_OUT"]).read() == "work|team-a"
    assert backup_config.load(vault)["destinations"][0]["target"] == "work/team-a"


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlinked_sync_folder_target_works_but_a_symlinked_backup_dir_is_refused(cli, vault, tmp_path):
    """~/Dropbox is often a symlink to the real sync folder: the owner's target is resolved, the backup dir inside it must be real."""
    real = tmp_path / "CloudStorage" / "Dropbox"
    real.mkdir(parents=True)
    link = tmp_path / "Dropbox"
    os.symlink(real, link)
    code, out = cli("configure", "--kind", "local", "--target", str(link))
    assert code == 0, out
    assert (real / "gilberto-backup" / ".probe").is_file()
    outside = tmp_path / "outside"
    outside.mkdir()
    os.rename(real / "gilberto-backup", tmp_path / "moved")
    os.symlink(outside, real / "gilberto-backup")
    code, out = cli("run")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_FAILED"
    assert os.listdir(outside) == []


def test_recover_requires_confirmation_and_clears_pending_journal(vault, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    backup._write_journal(str(vault), [])
    with pytest.raises(Exception):
        script._dispatch(['recover', '--into', str(vault)], os.environ)
    assert os.path.exists(backup._journal_path(str(vault)))
    result = script._dispatch(['recover', '--into', str(vault), '--confirm'], os.environ)
    assert result[2]['status'] == 'recovered'
    assert not os.path.exists(backup._journal_path(str(vault)))


def test_confirm_rejects_target_changed_after_preview(cli, vault, dest):
    cli('configure', '--kind', 'local', '--target', dest)
    cli('run')
    prev = cli('restore')[1]
    write(vault, 'notes/a.md', 'new user edit')
    code, out = cli('restore', '--snapshot', prev['snapshot'], '--plan-token', prev['plan_token'], '--confirm')
    assert code == 1 and out['errors'][0]['code'] == 'RESTORE_PLAN_CHANGED'
    assert open(os.path.join(vault, 'notes/a.md')).read() == 'new user edit'


def test_cloud_connector_must_not_accept_a_local_sync_ack(cli, vault, tmp_path):
    plugin = tmp_path / "connector-internxt-sync" / "skills" / "utility-internxt-backup"
    plugin.mkdir(parents=True)
    staged = tmp_path / "staged"
    (plugin / "transport.py").write_text(
        "from _lib import backup\n"
        "def make(profile, env, folder=None):\n"
        "    return backup.LocalTransport(env['STAGED'])\n"
    )
    env = {"GILBERTO_CONNECTORS_DIR": str(tmp_path), "STAGED": str(staged)}
    code, out = cli("configure", "--kind", "internxt", "--target", "default", env=env)
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_SCOPE_UNVERIFIED"
    assert not staged.exists()
    backup_config.add(vault, {"name": "internxt", "kind": "internxt", "target": "default"})
    code, out = cli("run", env=env)
    assert code == 1 and out["errors"][0]["results"][0]["code"] == "BACKUP_SCOPE_UNVERIFIED"
    assert not staged.exists()
    assert cli("status", env=env)[1]["destinations"][0]["last"]["status"] == "error"


def test_local_scope_and_remote_coverage_verified_separately(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    code, out = cli("run")
    snapshot = out["results"][0]["snapshot"]
    assert code == 0 and out["results"][0]["verification_scope"] == "local"
    code, out = cli("verify", "--snapshot", snapshot)
    assert code == 0
    v = out["results"][0]
    assert v["verification_scope"] == "local"
    assert v["missing_objects"] == 0 and v["integrity"] == "not-checked"
    assert cli("verify", "--snapshot", snapshot, "--full")[1]["results"][0]["integrity"] == "verified"
    cfg = backup_config.load(vault)
    t = backup.LocalTransport(os.path.join(dest, "gilberto-backup"))
    m = backup.read_snapshot(t, cfg["vault_id"], snapshot)
    missing = m["files"][0]["sha256"]
    Path(t._path(f"{cfg['vault_id']}/objects/{missing}")).unlink()
    code, out = cli("verify", "--snapshot", snapshot)
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_INCOMPLETE"
    assert out["errors"][0]["missing_objects"] == 1
    assert backup.latest(t, cfg["vault_id"]) == snapshot


@pytest.mark.parametrize("adapter", [
    "class T: pass\ndef make(profile, env): return T()\n",
    "from _lib import backup\nclass T(backup.LocalTransport): verification_scope = 'remote'\n"
    "def make(profile, env): return T(env['STAGED'])\n",
])
def test_cloud_scope_requires_explicit_remote_and_rejects_local_subclass(cli, tmp_path, adapter):
    plugin = tmp_path / "connector-internxt" / "skills" / "utility-internxt-backup"
    plugin.mkdir(parents=True)
    (plugin / "transport.py").write_text(adapter)
    code, out = cli("configure", "--kind", "internxt", "--target", "default",
                    env={"GILBERTO_CONNECTORS_DIR": str(tmp_path), "STAGED": str(tmp_path / "staged")})
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_SCOPE_UNVERIFIED"


def test_remote_verification_reports_inventory_and_hash_failures_without_writes(cli, vault, tmp_path, monkeypatch):
    # Remote fake deliberately uses an independent store, not the local sync folder.
    remote = backup.LocalTransport(str(tmp_path / "remote"))
    local = backup.LocalTransport(str(tmp_path / "local"))
    backup_config.add(vault, {"name": "internxt", "kind": "internxt", "target": "default"})
    vid = backup_config.load(vault)["vault_id"]
    snapshot = backup.run(vault, local, vid)["snapshot"]
    manifest_key = f"{vid}/snapshots/{snapshot}.json"
    manifest_bytes = local.get(manifest_key)
    manifest = json.loads(manifest_bytes)
    remote.put(manifest_key, manifest_bytes)

    class Remote:
        verification_scope = "remote"

        def list(self, prefix):
            return remote.list(prefix)

        def get(self, key):
            return remote.get(key)

    monkeypatch.setattr(script, "transport_for", lambda *_: Remote())
    code, out = cli("verify", "--snapshot", snapshot)
    assert code == 1
    assert out["errors"][0]["missing_objects"] == len({f["sha256"] for f in manifest["files"]})
    assert out["errors"][0]["verification_scope"] == "remote"
    for entry in manifest["files"]:
        key = f"{vid}/objects/{entry['sha256']}"
        remote.put(key, local.get(key))
    assert cli("verify", "--snapshot", snapshot, "--full")[1]["results"][0]["integrity"] == "verified"
    remote.put(key, b"wrong")
    assert cli("verify", "--snapshot", snapshot)[0] == 0  # presence only
    code, out = cli("verify", "--snapshot", snapshot, "--full")
    assert code == 1 and out["errors"][0]["code"] == "HASH_MISMATCH"
    assert remote.get(manifest_key) == manifest_bytes

    def rate_limited(_):
        raise ConnectorError("rate-limit")
    monkeypatch.setattr(remote, "list", rate_limited)
    assert cli("verify", "--snapshot", snapshot)[1]["errors"][0]["code"] == "rate-limit"


@pytest.fixture
def baseline_remote(vault, tmp_path, monkeypatch):
    write(vault, "notes/copy.md", "alpha")
    write(vault, "empty", b"")
    write(vault, "_secrets/private.env", "private")
    backup_config.add(vault, {"name": "internxt", "kind": "internxt", "target": "default"})
    store = backup.LocalTransport(str(tmp_path / "remote"))
    remote = SimpleNamespace(verification_scope="remote", get=store.get, put=store.put,
                             exists=store.exists, list=store.list)
    monkeypatch.setattr(script, "transport_for", lambda *_: remote)
    return remote, backup_config.load(vault)["vault_id"], tmp_path / "private.json"


def test_baseline_run_and_full_verify_count_paths_privately(cli, baseline_remote):
    remote, vid, path = baseline_remote
    code, run = cli("run", "--baseline", str(path))
    assert code == 0, run
    baseline = json.loads(path.read_text())
    result = run["results"][0]
    assert result["snapshot"] == baseline["snapshot"]
    assert result["excluded_by_reason"]["sensitive"] == 1
    args = ("verify", "--snapshot", result["snapshot"], "--full", "--baseline", str(path))
    code, checked = cli(*args)
    assert code == 0, checked
    verified = checked["results"][0]
    assert verified["verification_scope"] == "remote" and verified["integrity"] == "verified"
    assert verified["files"] == result["files"] == 6 and verified["unique_objects"] == 5
    assert verified["logical_bytes"] == result["logical_bytes"] == sum(f["size"] for f in baseline["files"])
    digest = backup.sha256(b"alpha")
    manifest = backup.read_snapshot(remote, vid, result["snapshot"])
    assert result["format_version"] == manifest["version"] == 2
    pack = next(key for key, members in manifest["packs"].items() if [digest, 5] in members)
    remote.put(f"{vid}/objects/{pack}", b"wrong")
    code, failed = cli(*args)
    assert code == 1 and failed["errors"][0]["code"] == "HASH_MISMATCH"
    for output in (run, checked, failed):
        for private in ("notes/", "_secrets/", str(path), "alpha", digest, pack, baseline["manifest_sha256"]):
            assert private not in json.dumps(output)


@pytest.mark.parametrize("case", ["inventory", "local", "missing-copy", "metadata", "wrong-snapshot"])
def test_baseline_verification_requires_exact_remote_snapshot(cli, vault, baseline_remote, case):
    remote, vid, path = baseline_remote
    snapshot = backup.run(vault, remote, vid, baseline=str(path))["snapshot"]
    key = f"{vid}/snapshots/{snapshot}.json"
    if case == "local":
        remote.verification_scope = "local"
    elif case == "missing-copy":
        # Isolate the path check: all unique objects and the manifest pin still agree.
        manifest = json.loads(remote.get(key))
        manifest["files"] = [f for f in manifest["files"] if f["path"] != "notes/copy.md"]
        remote.put(key, json.dumps(manifest).encode())
        baseline = json.loads(path.read_text())
        baseline["manifest_sha256"] = backup.sha256(remote.get(key))
        path.write_text(json.dumps(baseline))
    elif case == "metadata":
        manifest = json.loads(remote.get(key))
        manifest["created"] = "2000-01-01T00:00:00Z"
        remote.put(key, json.dumps(manifest, indent=1).encode())
    elif case == "wrong-snapshot":
        snapshot = "20000101T000000Z"
        remote.put(f"{vid}/snapshots/{snapshot}.json", remote.get(key))
    args = [] if case == "inventory" else ["--full"]
    code, out = cli("verify", "--snapshot", snapshot, "--baseline", str(path), *args)
    assert code == 1 and '"verified"' not in json.dumps(out)
    assert str(path) not in json.dumps(out) and "notes/" not in json.dumps(out)
    if case != "inventory":
        assert out["errors"][0]["code"] != "INVALID_ARGS"


def test_baseline_run_does_not_report_private_readback_details(cli, baseline_remote):
    remote, _, path = baseline_remote

    def fail_readback(key):
        raise ConnectorError("provider", key=key, reason="notes/copy.md")

    remote.get = fail_readback
    code, out = cli("run", "--baseline", str(path))
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_FAILED"
    assert "provider" in json.dumps(out) and "notes/" not in json.dumps(out) and "/objects/" not in json.dumps(out)


@pytest.fixture
def isolated_restore(vault, baseline_remote, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    remote, vid, path = baseline_remote
    snap = backup.run(vault, remote, vid, baseline=str(path))["snapshot"]
    target = tmp_path / "fresh"
    target.mkdir()
    return target, ("restore", "--snapshot", snap, "--into", str(target), "--baseline", str(path))


def test_baseline_restore_preview_and_exact_recovery(cli, vault, isolated_restore, baseline_remote):
    target, args = isolated_restore
    _, _, path = baseline_remote
    baseline = json.loads(path.read_text())
    expected = {f["path"]: (f["size"], f["sha256"]) for f in baseline["files"]}

    def inventory(root):
        return {p.relative_to(root).as_posix(): (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
                for p in Path(root).rglob("*") if p.is_file() and p.name != backup.LOCK_NAME}

    source = inventory(vault)
    code, preview = cli(*args)
    assert code == 0 and preview["status"] == "preview"
    assert not list(target.iterdir()) and inventory(vault) == source
    code, done = cli(*args, "--confirm", "--plan-token", preview["plan_token"])
    assert code == 0 and done["status"] == "restored"
    assert inventory(vault) == source
    assert inventory(target) == expected == {k: v for k, v in source.items() if not k.startswith("_secrets/")}
    assert done["files"] == len(expected) == 6 and done["logical_bytes"] == sum(size for size, _ in expected.values())
    for private in (str(target), str(path), "notes/", "_secrets/", "alpha", backup.sha256(b"alpha"), baseline["manifest_sha256"]):
        assert private not in json.dumps([preview, done])


@pytest.mark.parametrize("case", ["no-snapshot", "no-into", "nested", "occupied-vault", "local", "changed-manifest"])
def test_baseline_restore_refuses_invalid_preview(cli, vault, isolated_restore, baseline_remote, case):
    target, args = isolated_restore
    remote, vid, path = baseline_remote
    if case == "no-snapshot":
        args = args[:1] + args[3:]
    elif case == "no-into":
        args = args[:3] + args[5:]
    elif case == "nested":
        args = (*args[:4], os.path.join(vault, "nested"), *args[5:])
    elif case == "occupied-vault":
        write(target, "anatomy/anatomy.md", "mine")
    elif case == "local":
        remote.verification_scope = "local"
    else:
        key = f"{vid}/snapshots/{args[2]}.json"
        remote.put(key, remote.get(key) + b"\n")
    code, out = cli(*args)
    assert code == 1 and "plan_token" not in out and str(path) not in json.dumps(out)
    assert not os.path.exists(os.path.join(vault, "nested"))


def test_wrong_target_token_leaves_empty_target_ready_for_preview(cli, isolated_restore, tmp_path):
    target, args = isolated_restore
    other = tmp_path / "other"
    other.mkdir()
    code, preview = cli(*args[:4], str(other), *args[5:])
    assert code == 0
    code, out = cli(*args, "--confirm", "--plan-token", preview["plan_token"])
    assert code == 1 and out["errors"][0]["code"] == "RESTORE_PLAN_CHANGED"
    assert not list(target.iterdir())
    code, retry = cli(*args)
    assert code == 0 and retry["status"] == "preview"


@pytest.mark.parametrize("case", ["unbound-token", "changed-manifest", "corrupt-object"])
def test_baseline_restore_refuses_changed_confirmation(cli, isolated_restore, baseline_remote, case):
    target, args = isolated_restore
    remote, vid, path = baseline_remote
    code, preview = cli(*args)
    assert code == 0
    digest = backup.sha256(b"alpha")
    if case == "unbound-token":
        args = args[:-2]
    elif case == "changed-manifest":
        key = f"{vid}/snapshots/{args[2]}.json"
        remote.put(key, remote.get(key) + b"\n")
    else:
        remote.put(f"{vid}/objects/{digest}", b"wrong")
    code, out = cli(*args, "--confirm", "--plan-token", preview["plan_token"])
    assert code == 1 and out["status"] == "error"
    assert set(os.listdir(target)) <= {backup.LOCK_NAME}
    assert not any(s in json.dumps(out) for s in (str(path), digest, "notes/"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX placement hook")
@pytest.mark.parametrize("case", ["source", "extra", "changed"])
def test_baseline_restore_rechecks_both_trees(cli, vault, isolated_restore, monkeypatch, case):
    target, args = isolated_restore
    code, preview = cli(*args)
    assert code == 0
    replace = backup._replace_posix

    def drift(source, dest, *a, **kw):
        replace(source, dest, *a, **kw)
        if case == "source":
            write(vault, "notes/a.md", "other")
        elif case == "extra":
            write(target, "extra.md")
        else:
            Path(dest).write_bytes(b"x" * os.path.getsize(dest))

    monkeypatch.setattr(backup, "_replace_posix", drift)
    code, out = cli(*args, "--confirm", "--plan-token", preview["plan_token"])
    assert code == 1 and out["status"] == "error" and "notes/" not in json.dumps(out)
    assert (out["errors"][0]["code"] == "BACKUP_SOURCE_CHANGED") == (case == "source")


def test_legacy_success_is_unverified_until_new_scoped_run(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    snapshot = cli("run")[1]["results"][0]["snapshot"]
    state = Path(vault) / backup.STATE_NAME
    data = json.loads(state.read_text())
    del data["local-gilberto"]["verification_scope"]
    state.write_text(json.dumps(data))
    last = cli("status")[1]["destinations"][0]["last"]
    assert last["status"] == "unverified" and last["snapshot"] == snapshot
    assert cli("run")[0] == 0
    assert cli("status")[1]["destinations"][0]["last"]["verification_scope"] == "local"


def test_repair_command_demands_confirmed_single_writer_and_remote_destination(cli, vault, dest):
    cli("configure", "--kind", "local", "--target", dest)
    result = cli("run")[1]["results"][0]
    args = ("repair", "--destination", "local-gilberto", "--snapshot", result["snapshot"], "--from-local", dest)
    assert cli(*args)[1]["errors"][0]["code"] == "INVALID_ARGS"
    assert cli(*args, "--confirm")[1]["errors"][0]["code"] == "INVALID_ARGS"
    assert cli(*args, "--confirm", "--single-writer")[1]["errors"][0]["code"] == "BACKUP_SCOPE_UNVERIFIED"
    assert cli(*args, "--confirm", "--single-writer", "--max-objects", "101")[1]["errors"][0]["code"] == "INVALID_ARGS"


@pytest.fixture
def resumable_repair(cli, vault, tmp_path, monkeypatch):
    import contextlib
    backup_config.add(vault, {"name": "internxt", "kind": "internxt", "target": "default/vault-backup"})
    vid = backup_config.load(vault)["vault_id"]
    source = backup.LocalTransport(str(tmp_path / "source"))
    store = backup.LocalTransport(str(tmp_path / "remote"))
    snapshot = backup.run(vault, source, vid)["snapshot"]
    key = f"{vid}/snapshots/{snapshot}.json"
    manifest = source.get(key)
    store.put(key, manifest)

    class Remote:
        verification_scope = "remote"
        lists = 0
        puts = []
        fail_after = None

        def repair_session(self):
            return contextlib.nullcontext()

        def get(self, key):
            return store.get(key)

        def list(self, prefix):
            self.lists += 1
            return store.list(prefix)

        def exists(self, key):
            return store.exists(key)

        def put_missing(self, key, data):
            if self.fail_after is not None and len(self.puts) >= self.fail_after:
                raise ConnectorError("rate-limit")
            assert not store.exists(key)
            self.puts.append(key)
            store.put(key, data)

    remote = Remote()
    monkeypatch.setattr(script, "transport_for", lambda *_: remote)
    args = ("repair", "--destination", "internxt", "--snapshot", snapshot, "--from-local", source.base,
            "--confirm", "--single-writer", "--resume-plan")
    plan_dir = Path(vault).parent / ".gilberto" / "repair-plans"
    return remote, store, source, vid, snapshot, args, plan_dir


def test_resumable_repair_lists_once_and_requires_final_verification(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    code, first = cli(*args, "--max-objects", "1")
    assert code == 0 and first["uploaded"] == 1 and first["inventory_scanned"] is True
    assert remote.lists == 1
    paths = list(plan_dir.glob("*.json"))
    assert len(paths) == 1
    if os.name != "nt":
        assert paths[0].stat().st_mode & 0o077 == 0
    code, second = cli(*args, "--max-objects", "100")
    assert code == 0 and second["remaining_hints"] == 0
    assert second["inventory_scanned"] is False and remote.lists == 1
    assert second["coverage"] == "verification-required"
    assert "remaining_missing" not in second
    assert backup.verify_snapshot(remote, vid, snapshot, full=True)["integrity"] == "verified"


def test_resume_after_rate_limit_keeps_verified_progress_and_no_relist(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    remote.fail_after = 1
    code, out = cli(*args, "--max-objects", "3")
    assert code == 1 and out["errors"][0]["code"] == "rate-limit"
    assert out["errors"][0]["uploaded"] == 1 and remote.lists == 1
    written = tuple(remote.puts)
    remote.fail_after = None
    code, resumed = cli(*args, "--max-objects", "100")
    assert code == 0 and resumed["remaining_hints"] == 0 and remote.lists == 1
    assert all(remote.puts.count(k) == 1 for k in written)
    assert backup.verify_snapshot(remote, vid, snapshot, full=True)["integrity"] == "verified"


def test_plan_exhaustion_is_not_coverage_and_explicit_refresh_repicks_loss(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "100")[0] == 0
    key = remote.puts[-1]
    Path(store._path(key)).unlink()
    before = len(remote.puts)
    code, exhausted = cli(*args, "--max-objects", "100")
    assert code == 0 and exhausted["remaining_hints"] == 0
    assert exhausted["coverage"] == "verification-required" and remote.lists == 1
    assert len(remote.puts) == before and not store.exists(key)
    code, refreshed = cli(*args, "--refresh-plan", "--max-objects", "1")
    assert code == 0 and refreshed["inventory_scanned"] is True and remote.lists == 2
    assert store.exists(key) and len(remote.puts) == before + 1


def test_malformed_plan_cannot_authorize_digest_outside_manifest(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "1")[0] == 0
    plan = next(plan_dir.glob("*.json"))
    data = json.loads(plan.read_text())
    data["pending"].append("f" * 64)
    plan.write_text(json.dumps(data))
    before = list(remote.puts)
    code, out = cli(*args, "--max-objects", "100")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert remote.puts == before and remote.lists == 1


def test_resume_hint_for_valid_remote_object_skips_and_corruption_stops(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "1")[0] == 0
    plan = next(plan_dir.glob("*.json"))
    first = json.loads(plan.read_text())["pending"][0]
    key = f"{vid}/objects/{first}"
    store.put(key, source.get(key))
    before = list(remote.puts)
    code, out = cli(*args, "--max-objects", "1")
    assert code == 0 and out["already_present"] == 1 and out["uploaded"] == 0
    assert remote.puts == before and remote.lists == 1
    next_digest = json.loads(plan.read_text())["pending"][0]
    store.put(f"{vid}/objects/{next_digest}", b"corrupt")
    old = plan.read_bytes()
    code, out = cli(*args, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "HASH_MISMATCH"
    assert plan.read_bytes() == old and remote.puts == before


def test_plan_binding_refuses_manifest_and_destination_change(cli, vault, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "1")[0] == 0
    plan = next(plan_dir.glob("*.json"))
    old = plan.read_bytes()
    before = list(remote.puts)
    key = f"{vid}/snapshots/{snapshot}.json"
    original = source.get(key)
    source.put(key, original + b" ")
    store.put(key, original + b" ")
    code, out = cli(*args, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_MANIFEST_CHANGED"
    assert remote.puts == before and plan.read_bytes() == old
    source.put(key, original)
    store.put(key, original)
    cfg = backup_config.load(vault)
    cfg["destinations"][0]["target"] = "default/other-folder"
    backup_config.save(vault, cfg)
    code, out = cli(*args, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert remote.puts == before and plan.read_bytes() == old and remote.lists == 1


def test_plan_checkpoint_failure_preserves_hint_and_fresh_retry_skips_valid(cli, resumable_repair, monkeypatch):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    original = backup.LocalTransport.put
    writes = []
    def fail_second_plan_write(self, key, data):
        if self.base == str(plan_dir):
            writes.append(key)
            if len(writes) == 2:
                raise ConnectorError("provider", reason="disk error")
        return original(self, key, data)
    monkeypatch.setattr(backup.LocalTransport, "put", fail_second_plan_write)
    code, out = cli(*args, "--max-objects", "3")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_IO"
    assert out["errors"][0]["uploaded"] == 1 and len(remote.puts) == 1
    plan = next(plan_dir.glob("*.json"))
    assert remote.puts[0].split("/")[-1] == json.loads(plan.read_text())["pending"][0]
    monkeypatch.setattr(backup.LocalTransport, "put", original)
    code, resumed = cli(*args, "--max-objects", "100")
    assert code == 0 and resumed["already_present"] == 1 and resumed["remaining_hints"] == 0
    assert remote.lists == 1 and len(set(remote.puts)) == len(remote.puts)
    assert backup.verify_snapshot(remote, vid, snapshot, full=True)["integrity"] == "verified"


def test_plan_ambiguous_write_readback_fails_then_resume_without_overwrite(cli, resumable_repair, monkeypatch):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    original = remote.get
    def fail_readback(key):
        if key in remote.puts:
            raise ConnectorError("rate-limit")
        return original(key)
    monkeypatch.setattr(remote, "get", fail_readback)
    code, out = cli(*args, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "rate-limit"
    assert out["errors"][0]["uploaded"] == 0 and len(remote.puts) == 1
    plan = next(plan_dir.glob("*.json"))
    assert remote.puts[0].split("/")[-1] == json.loads(plan.read_text())["pending"][0]
    monkeypatch.setattr(remote, "get", original)
    code, out = cli(*args, "--max-objects", "100")
    assert code == 0 and out["already_present"] == 1 and out["remaining_hints"] == 0
    assert len(set(remote.puts)) == len(remote.puts) and remote.lists == 1


def test_refresh_failure_preserves_existing_plan(cli, resumable_repair, monkeypatch):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "1")[0] == 0
    plan = next(plan_dir.glob("*.json"))
    old, before = plan.read_bytes(), list(remote.puts)
    def fail(_):
        raise ConnectorError("rate-limit")
    monkeypatch.setattr(remote, "list", fail)
    code, out = cli(*args, "--refresh-plan", "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "rate-limit"
    assert plan.read_bytes() == old and remote.puts == before


def test_resume_plan_refuses_unsafe_home_and_symlink_plan(cli, vault, tmp_path, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    code, out = cli(*args, "--max-objects", "1", env={"HOME": vault})
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert not remote.puts and remote.lists == 0
    assert cli(*args, "--max-objects", "1")[0] == 0
    plan = next(plan_dir.glob("*.json"))
    replacement = tmp_path / "external-plan"
    replacement.write_bytes(plan.read_bytes())
    plan.unlink()
    plan.symlink_to(replacement)
    before = list(remote.puts)
    code, out = cli(*args, "--max-objects", "2")
    assert code == 1 and out["errors"][0]["code"] == "UNSAFE_PATH"
    assert remote.puts == before and remote.lists == 1


def test_plan_duplicate_json_keys_are_invalid_even_on_refresh(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "1")[0] == 0
    plan = next(plan_dir.glob("*.json"))
    original = plan.read_text()
    plan.write_text('{"version":1,' + original[1:])
    before = list(remote.puts)
    code, out = cli(*args, "--refresh-plan", "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert remote.puts == before and remote.lists == 1


def test_plan_source_binding_refuses_copy_to_other_store(cli, tmp_path, resumable_repair):
    import shutil
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    assert cli(*args, "--max-objects", "1")[0] == 0
    other = tmp_path / "other-source"
    shutil.copytree(source.base, other)
    moved = tuple(str(other) if v == source.base else v for v in args)
    before = list(remote.puts)
    code, out = cli(*moved, "--max-objects", "100")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert remote.puts == before and remote.lists == 1


def test_plan_hint_does_not_authorize_sensitive_object(cli, vault, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    write(vault, "_secrets/private.txt", "synthetic-sensitive")
    newer = backup.run(vault, source, vid, now="2027-01-01T00:00:00Z", include_sensitive=True)["snapshot"]
    manifest_key = f"{vid}/snapshots/{newer}.json"
    manifest = source.get(manifest_key)
    store.put(manifest_key, manifest)
    sensitive = next(f["sha256"] for f in json.loads(manifest)["files"] if f["path"].startswith("_secrets/"))
    for f in json.loads(manifest)["files"]:
        if f["sha256"] != sensitive:
            key = f"{vid}/objects/{f['sha256']}"
            store.put(key, source.get(key))
    selected = tuple(newer if v == snapshot else v for v in args)
    code, out = cli(*selected, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_SENSITIVE_REPAIR_REQUIRED"
    assert remote.puts == [] and remote.lists == 1
    code, out = cli(*selected, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_SENSITIVE_REPAIR_REQUIRED"
    assert remote.puts == [] and remote.lists == 1


def test_refresh_flag_requires_resumable_plan(cli, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    no_plan = tuple(v for v in args if v != "--resume-plan")
    code, out = cli(*no_plan, "--refresh-plan")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    assert remote.puts == [] and remote.lists == 0


def test_resume_plan_stops_if_local_manifest_changes_during_batch(cli, resumable_repair, monkeypatch):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    key = f"{vid}/snapshots/{snapshot}.json"
    before = source.get(key)
    original = remote.list
    def mutate_source(prefix):
        result = original(prefix)
        source.put(key, before + b" ")
        return result
    monkeypatch.setattr(remote, "list", mutate_source)
    code, out = cli(*args, "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_MANIFEST_CHANGED"
    assert remote.puts == []


def test_seeded_plan_uses_digest_hints_only_and_never_claims_completeness(cli, tmp_path, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    manifest = backup.read_snapshot(source, vid, snapshot)
    digests = sorted({f["sha256"] for f in manifest["files"]})
    hint = tmp_path / "verified-inventory-hints.txt"
    hint.write_text(digests[0] + "\n")
    code, out = cli(*args, "--seed-hints", str(hint), "--max-objects", "100")
    assert code == 0 and out["hints_seeded"] is True and out["inventory_scanned"] is False
    assert out["remaining_hints"] == 0 and out["coverage"] == "verification-required"
    assert len(remote.puts) == 1 and remote.lists == 0
    code, checked = cli("verify", "--destination", "internxt", "--snapshot", snapshot, "--full")
    assert code == 1 and checked["errors"][0]["code"] == "BACKUP_INCOMPLETE"
    assert checked["errors"][0]["missing_objects"] == len(digests) - 1
    code, out = cli(*args, "--seed-hints", str(hint))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"  # cannot silently replace plan
    hint.write_text("\n".join(digests[1:]) + "\n")
    code, out = cli(*args, "--refresh-plan", "--seed-hints", str(hint), "--max-objects", "100")
    assert code == 0 and out["hints_seeded"] and not out["inventory_scanned"]
    assert out["remaining_hints"] == 0 and backup.verify_snapshot(remote, vid, snapshot, full=True)["integrity"] == "verified"


@pytest.mark.parametrize("invalid", ["foreign", "duplicate", "metadata", "blankline", "oversized"])
def test_seed_rejects_nonmember_duplicate_malformed_or_oversized_hints(cli, tmp_path, resumable_repair, invalid):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    digest = backup.read_snapshot(source, vid, snapshot)["files"][0]["sha256"]
    content = {"foreign": "f" * 64, "duplicate": digest + "\n" + digest,
               "metadata": '{"destination":"something"}', "blankline": digest + "\n\n",
               "oversized": digest * 1000}[invalid]
    hint = tmp_path / "hints.txt"
    hint.write_text(content)
    code, out = cli(*args, "--seed-hints", str(hint), "--max-objects", "1")
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert remote.puts == [] and remote.lists == 0
    assert not plan_dir.exists()


def test_seed_requires_abs_regular_outside_vault_and_source(cli, vault, tmp_path, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    digest = backup.read_snapshot(source, vid, snapshot)["files"][0]["sha256"]
    good = tmp_path / "hints.txt"
    good.write_text(digest)
    link = tmp_path / "link.txt"
    link.symlink_to(good)
    inside = Path(vault) / "hints.txt"
    inside.write_text(digest)
    for path in (str(link), str(inside), "relative.txt", str(tmp_path)):
        code, out = cli(*args, "--seed-hints", path, "--max-objects", "1")
        assert code == 1 and out["errors"][0]["code"] in ("INVALID_ARGS", "UNSAFE_PATH", "BACKUP_REPAIR_PLAN_INVALID")
    assert remote.puts == [] and remote.lists == 0


def test_empty_seed_reports_verification_required_without_writes(cli, tmp_path, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    hint = tmp_path / "empty-hints.txt"
    hint.write_bytes(b"")
    code, out = cli(*args, "--seed-hints", str(hint), "--max-objects", "100")
    assert code == 0 and out["hints_seeded"] and out["remaining_hints"] == 0
    assert out["coverage"] == "verification-required" and "remaining_missing" not in out
    assert remote.puts == [] and remote.lists == 0
    assert cli("verify", "--destination", "internxt", "--snapshot", snapshot, "--full")[0] == 1


def test_seed_refresh_does_not_override_mismatched_identity(cli, vault, tmp_path, resumable_repair):
    remote, store, source, vid, snapshot, args, plan_dir = resumable_repair
    hint = tmp_path / "hints.txt"
    digest = backup.read_snapshot(source, vid, snapshot)["files"][0]["sha256"]
    hint.write_text(digest)
    assert cli(*args, "--seed-hints", str(hint), "--max-objects", "1")[0] == 0
    checkpoint = next(plan_dir.glob("*.json"))
    before, puts = checkpoint.read_bytes(), list(remote.puts)
    cfg = backup_config.load(vault)
    cfg["destinations"][0]["target"] = "default/other-folder"
    backup_config.save(vault, cfg)
    code, out = cli(*args, "--refresh-plan", "--seed-hints", str(hint))
    assert code == 1 and out["errors"][0]["code"] == "BACKUP_REPAIR_PLAN_INVALID"
    assert remote.puts == puts and remote.lists == 0 and checkpoint.read_bytes() == before
