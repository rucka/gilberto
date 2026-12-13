import json
import os
import stat
import sys

import pyrage
import pytest
from _lib import bundle, secrets
from _lib.tests.test_secrets import Keychain

PW = "correct horse battery"  # same as conftest
VALUES = {("google", "learnn"): "SECRET-A", ("google", "personal"): "SECRET-B", ("slack", "default"): "SECRET-C"}


@pytest.fixture
def stored(bundle_home):
    for (p, pr), v in VALUES.items():
        secrets.set(p, pr, v)


def test_exports_all_profiles_mode_600(export, stored, tmp_path):  # AC-1
    out = tmp_path / "b.age"
    code, res, err = export("--out", str(out))
    assert code == 0, res
    assert res == {"status": "ok", "out": str(out.resolve()), "count": 3, "entries": ["google:learnn", "google:personal", "slack:default"]}
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    data = out.read_bytes()
    assert data.startswith(b"age-encryption.org/v1\n-> scrypt ")
    entries = bundle.decrypt(data, PW)
    assert {(e["provider"], e["profile"]): e["value"] for e in entries} == VALUES
    assert all(v not in str(res) + err for v in VALUES.values())


def test_keychain_profiles_exported(export, bundle_home, bundle_vault, tmp_path, monkeypatch):  # AC-1 (keychain + integrations config)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(secrets.shutil, "which", lambda n: "/bin/" + n)
    monkeypatch.setattr(secrets, "_run", Keychain())
    (bundle_vault / "anatomy/integrations/google").mkdir(parents=True)
    (bundle_vault / "anatomy/integrations/google/learnn.md").write_text("---\nprovider: google\n---\n")
    secrets.set("google", "learnn", "KC-SECRET")
    code, res, _ = export("--out", str(tmp_path / "b.age"))
    assert code == 0 and res["entries"] == ["google:learnn"]
    assert bundle.decrypt((tmp_path / "b.age").read_bytes(), PW)[0]["value"] == "KC-SECRET"


def test_overwrite_existing_with_force_keeps_600(export, stored, tmp_path):
    out = tmp_path / "b.age"
    out.write_text("old")
    out.chmod(0o644)
    code, res, _ = export("--out", str(out))
    assert code == 1 and res["errors"][0]["code"] == "OUT_EXISTS"
    assert out.read_text() == "old"
    code, res, _ = export("--out", str(out), "--force")
    assert code == 0
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert len(bundle.decrypt(out.read_bytes(), PW)) == 3


@pytest.mark.parametrize("rel", ["b.age", "me/b.age", "anatomy/b.age", "."])
def test_vault_path_refused(export, stored, bundle_vault, tree, rel):  # AC-2
    before = tree(bundle_vault)
    code, res, _ = export("--out", str(bundle_vault / rel), "--force")
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"
    assert tree(bundle_vault) == before


def test_relative_out_inside_vault_refused(export, stored, bundle_vault, tree, monkeypatch):  # AC-2
    monkeypatch.chdir(bundle_vault / "me")
    before = tree(bundle_vault)
    code, res, _ = export("--out", "../b.age")
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"
    assert tree(bundle_vault) == before


def test_symlinked_dir_into_vault_refused(export, stored, bundle_vault, tree, tmp_path):  # AC-2 (realpath)
    link = tmp_path / "outside"
    link.symlink_to(bundle_vault / "me")
    before = tree(bundle_vault)
    code, res, _ = export("--out", str(link / "b.age"))
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"
    assert tree(bundle_vault) == before


def test_symlinked_file_into_vault_refused(export, stored, bundle_vault, tree, tmp_path):  # AC-2 (dangling symlink followed)
    link = tmp_path / "b.age"
    link.symlink_to(bundle_vault / "me" / "b.age")
    before = tree(bundle_vault)
    code, res, _ = export("--out", str(link), "--force")
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"
    assert tree(bundle_vault) == before


def test_vault_reached_via_symlinked_root(export, stored, bundle_vault, tmp_path):  # AC-2: GILBERTO_ROOT itself a symlink
    alias = tmp_path / "alias"
    alias.symlink_to(bundle_vault)
    code, res, _ = export("--out", str(bundle_vault / "b.age"), env={"GILBERTO_ROOT": str(alias), "GILBERTO_BUNDLE_PASSPHRASE": PW})
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"


def test_case_variant_vault_path_refused(export, stored, bundle_vault, tree):  # AC-2: case-insensitive volume
    variant = bundle_vault.parent / bundle_vault.name.upper()
    if not variant.exists():
        pytest.skip("case-sensitive filesystem")
    before = tree(bundle_vault)
    code, res, _ = export("--out", str(variant / "me" / "b.age"))
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"
    assert tree(bundle_vault) == before


def test_vault_guard_compares_identity_not_text(export, stored, bundle_vault, tree, monkeypatch):  # AC-2: fs-independent
    same = lambda a, b: os.path.realpath(a).lower() == os.path.realpath(b).lower()  # a case-insensitive volume
    monkeypatch.setattr(os.path, "samefile", same)
    monkeypatch.setattr(os.path, "lexists", lambda p: True)
    before = tree(bundle_vault)
    code, res, _ = export("--out", str(bundle_vault.parent / bundle_vault.name.upper() / "me" / "b.age"))
    assert code == 1 and res["errors"][0]["code"] == "VAULT_PATH_REFUSED"
    assert tree(bundle_vault) == before


def test_sibling_prefix_dir_allowed(export, stored, bundle_vault):
    out = bundle_vault.parent / (bundle_vault.name + "-backup.age")
    code, res, _ = export("--out", str(out))
    assert code == 0, res


def test_no_secrets(export, bundle_home, tmp_path):  # AC-8
    out = tmp_path / "b.age"
    code, res, _ = export("--out", str(out))
    assert code == 1 and res["errors"][0]["code"] == "NO_SECRETS"
    assert not out.exists()


def test_passphrase_never_argv(export, stored, tmp_path):  # AC-9
    out = tmp_path / "b.age"
    for argv in (["--passphrase", "hunter2"], ["--passphrase=hunter2"], ["hunter2"]):
        code, res, err = export("--out", str(out), *argv)
        assert code == 1 and res["errors"][0]["code"] == "INVALID_ARGS"
        assert "hunter2" not in str(res) + err
    assert not out.exists()


def test_passphrase_required(export, stored, tmp_path, bundle_vault, monkeypatch):  # AC-9: no env, no TTY
    monkeypatch.setattr(bundle.sys, "stdin", open(os.devnull))
    out = tmp_path / "b.age"
    code, res, _ = export("--out", str(out), env={"GILBERTO_ROOT": str(bundle_vault)})
    assert code == 1 and res["errors"][0]["code"] == "PASSPHRASE_REQUIRED"
    assert not out.exists()


def test_never_prints_values(export, stored, tmp_path):  # AC-9
    code, res, err = export("--out", str(tmp_path / "b.age"))
    text = str(res) + err
    assert code == 0
    assert PW not in text and all(v not in text for v in VALUES.values())


def test_missing_parent_dir(export, stored, tmp_path):
    code, res, _ = export("--out", str(tmp_path / "nope" / "b.age"))
    assert code == 1 and res["errors"][0]["code"] == "OUT_UNWRITABLE"
    assert list(tmp_path.glob("**/*.tmp.*")) == []


def test_out_is_directory(export, stored, tmp_path):
    code, res, _ = export("--out", str(tmp_path), "--force")
    assert code == 1 and res["errors"][0]["code"] == "OUT_UNWRITABLE"


def test_root_required(export, stored, tmp_path):
    code, res, _ = export("--out", str(tmp_path / "b.age"), env={"GILBERTO_BUNDLE_PASSPHRASE": PW})
    assert code == 1 and res["errors"][0]["code"] == "INVALID_PATH"


def test_bundle_payload_shape(export, stored, tmp_path):  # business rule: JSON {version:1, entries}
    export("--out", str(tmp_path / "b.age"))
    doc = json.loads(pyrage.passphrase.decrypt((tmp_path / "b.age").read_bytes(), PW))
    assert doc["version"] == 1 and sorted(doc) == ["entries", "version"]
