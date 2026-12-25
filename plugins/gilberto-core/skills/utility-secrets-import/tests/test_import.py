import json
import os
import sys
from pathlib import Path

import pyrage
import pytest

from _lib import bundle, secrets
from _lib.tests.test_secrets import Keychain

PW = "correct horse battery"
ENV = {bundle.ENV: PW}
VALUES = {("google", "learnn"): "SECRET-A", ("google", "personal"): "SECRET-B", ("slack", "default"): "SECRET-C"}
EXPORT = Path(__file__).resolve().parents[2] / "utility-secrets-export" / "script.py"


@pytest.fixture(scope="module")
def data():
    return bundle.encrypt([{"provider": p, "profile": pr, "value": v} for (p, pr), v in VALUES.items()], PW)


@pytest.fixture
def path(tmp_path, data):
    f = tmp_path / "b.age"
    f.write_bytes(data)
    return str(f)


def stored():
    return {pair: secrets.get(*pair) for pair in secrets.list()}


def store_dir(bundle_home):
    d = bundle_home / ".config"
    return {str(p): p.read_bytes() for p in d.rglob("*") if p.is_file()} if d.exists() else {}


def test_imports_all_via_secrets_set(import_, bundle_home, path, monkeypatch):  # AC-3
    calls = []
    real = secrets.set
    monkeypatch.setattr(secrets, "set", lambda *a: calls.append(a[:2]) or real(*a))
    code, res, err = import_("--in", path, env=ENV)
    assert code == 0, res
    assert res == {"status": "ok", "imported": ["google:learnn", "google:personal", "slack:default"], "overwritten": [], "skipped": []}
    assert sorted(calls) == sorted(VALUES)
    assert stored() == VALUES


def test_keychain_backend(import_, bundle_home, path, monkeypatch):  # AC-3: keychain first
    monkeypatch.setattr(sys, "platform", "darwin")
    k = Keychain()
    monkeypatch.setattr(secrets.shutil, "which", lambda n: "/bin/" + n)
    monkeypatch.setattr(secrets, "_run", k)
    code, _, _ = import_("--in", path, env=ENV)
    assert code == 0
    assert sorted(k.store) == ["gilberto/google/learnn", "gilberto/google/personal", "gilberto/slack/default"]
    assert not (bundle_home / ".config").exists()


def test_keychain_unavailable_falls_back_to_file(import_, bundle_home, path, monkeypatch):  # AC-3, edge (#61)
    monkeypatch.setattr(secrets.shutil, "which", lambda n: "/bin/" + n)
    monkeypatch.setattr(secrets, "_run", Keychain(fail=True))
    code, _, _ = import_("--in", path, env=ENV)
    assert code == 0
    assert (bundle_home / ".config/gilberto/secrets/google/learnn.env").is_file()
    assert stored() == VALUES


@pytest.mark.parametrize("kind", ["wrong", "corrupt", "truncated", "empty"])
def test_bad_bundle_writes_nothing(import_, bundle_home, path, kind):  # AC-4
    secrets.set("other", "default", "keep")
    before = store_dir(bundle_home)
    raw = Path(path).read_bytes()
    env = {bundle.ENV: "nope"} if kind == "wrong" else ENV
    corrupted = corrupt_bundle(raw)
    assert corrupted != raw
    Path(path).write_bytes({"wrong": raw, "corrupt": corrupted, "truncated": raw[:-7], "empty": b""}[kind])
    code, res, err = import_("--in", path, env=env)
    assert code == 1 and res["errors"][0]["code"] == "BUNDLE_DECRYPT_FAILED"
    assert store_dir(bundle_home) == before


def corrupt_bundle(raw):
    return raw[:60] + bytes([raw[60] ^ 1]) + raw[61:]


def test_corruption_changes_every_possible_byte():
    for value in range(256):
        raw = b"a" * 60 + bytes([value]) + b"b"
        assert corrupt_bundle(raw) != raw


def test_unknown_version_refused(import_, bundle_home, tmp_path):  # edge: version unknown
    f = tmp_path / "v2.age"
    f.write_bytes(pyrage.passphrase.encrypt(json.dumps({"version": 2, "entries": []}).encode(), PW))
    code, res, _ = import_("--in", str(f), env=ENV)
    assert code == 1 and res["errors"][0]["code"] == "BUNDLE_VERSION_UNSUPPORTED"
    assert store_dir(bundle_home) == {}


def test_identical_skipped(import_, bundle_home, path, monkeypatch):  # AC-5
    import_("--in", path, env=ENV)
    monkeypatch.setattr(secrets, "set", lambda *a: pytest.fail("rewrote an identical secret"))
    code, res, _ = import_("--in", path, env=ENV)
    assert code == 0
    assert res == {"status": "ok", "imported": [], "overwritten": [], "skipped": ["google:learnn", "google:personal", "slack:default"]}


def test_conflict_not_overwritten(import_, bundle_home, path):  # AC-6
    secrets.set("google", "learnn", "LOCAL")
    code, res, err = import_("--in", path, env=ENV)
    assert code == 1
    e = res["errors"][0]
    assert e["code"] == "CONFLICT" and e["conflicts"] == ["google:learnn"] and "--force" in e["fix"]
    assert stored() == {("google", "learnn"): "LOCAL"}  # nothing written, conflict untouched
    assert "LOCAL" not in str(res) + err and "SECRET-A" not in str(res) + err


def test_conflict_overwritten_with_force(import_, bundle_home, path):  # AC-6
    secrets.set("google", "learnn", "LOCAL")
    secrets.set("google", "personal", "SECRET-B")
    code, res, _ = import_("--in", path, "--force", env=ENV)
    assert code == 0
    assert res == {"status": "ok", "imported": ["slack:default"], "overwritten": ["google:learnn"], "skipped": ["google:personal"]}
    assert stored() == VALUES


def test_profile_filter(import_, bundle_home, path):  # AC-7
    secrets.set("google", "personal", "LOCAL")  # differs, but not selected: untouched, no conflict
    code, res, _ = import_("--in", path, "--profile", "google:learnn", env=ENV)
    assert code == 0
    assert res == {"status": "ok", "imported": ["google:learnn"], "overwritten": [], "skipped": []}
    assert stored() == {("google", "learnn"): "SECRET-A", ("google", "personal"): "LOCAL"}


def test_profile_absent_from_bundle(import_, bundle_home, path):  # edge
    code, res, _ = import_("--in", path, "--profile", "github:work", env=ENV)
    assert code == 1 and res["errors"][0]["code"] == "PROFILE_NOT_IN_BUNDLE"
    assert store_dir(bundle_home) == {}


@pytest.mark.parametrize("bad", ["google", "google:", ":x", "Google:x", "google:a/b", "a:b:c"])
def test_profile_malformed(import_, bundle_home, path, bad):
    code, res, _ = import_("--in", path, "--profile", bad, env=ENV)
    assert code == 1 and res["errors"][0]["code"] == "INVALID_ARGS"
    assert store_dir(bundle_home) == {}


def test_passphrase_never_argv(import_, bundle_home, path):  # AC-9
    for argv in (["--passphrase", "hunter2"], ["--passphrase=hunter2"], ["hunter2"]):
        code, res, err = import_("--in", path, *argv, env=ENV)
        assert code == 1 and res["errors"][0]["code"] == "INVALID_ARGS"
        assert "hunter2" not in str(res) + err
    assert store_dir(bundle_home) == {}


def test_passphrase_required(import_, bundle_home, path, monkeypatch):  # AC-9
    monkeypatch.setattr(bundle.sys, "stdin", open(os.devnull))
    code, res, _ = import_("--in", path, env={})
    assert code == 1 and res["errors"][0]["code"] == "PASSPHRASE_REQUIRED"


def test_never_prints_values(import_, bundle_home, path):  # AC-9
    secrets.set("google", "learnn", "LOCAL")
    outs = [import_("--in", path, env=ENV), import_("--in", path, "--force", env=ENV), import_("--in", path, env=ENV)]
    text = "".join(str(r) + e for _, r, e in outs)
    assert PW not in text and "LOCAL" not in text and all(v not in text for v in VALUES.values())


def test_missing_bundle(import_, bundle_home, tmp_path):
    code, res, _ = import_("--in", str(tmp_path / "nope.age"), env=ENV)
    assert code == 1 and res["errors"][0]["code"] == "BUNDLE_UNREADABLE"


def test_roundtrip_new_machine(import_, bundle_home, load_script, bundle_vault, tmp_path, monkeypatch, capsys):  # export -> import
    for (p, pr), v in VALUES.items():
        secrets.set(p, pr, v)
    out = tmp_path / "move.age"
    exp = load_script("utility_secrets_export_rt", EXPORT)
    assert exp.main(["--out", str(out)], {"GILBERTO_ROOT": str(bundle_vault), **ENV}) == 0
    new_home = tmp_path / "new-home"
    new_home.mkdir()
    monkeypatch.setenv("HOME", str(new_home))
    assert secrets.list() == []
    code, res, _ = import_("--in", str(out), env=ENV)
    assert code == 0 and len(res["imported"]) == 3
    assert stored() == VALUES
