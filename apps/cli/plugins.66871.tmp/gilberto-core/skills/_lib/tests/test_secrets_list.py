import sys

import pytest

from _lib import secrets
from _lib.tests.test_secrets import Keychain


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(secrets.shutil, "which", lambda _: None)
    return tmp_path / "home"


@pytest.fixture
def kc(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    k = Keychain()
    monkeypatch.setattr(secrets.shutil, "which", lambda n: "/bin/" + n)
    monkeypatch.setattr(secrets, "_run", k)
    return k


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "vault"
    d = r / "anatomy" / "integrations"
    (d / "google").mkdir(parents=True)
    (d / "google" / "learnn.md").write_text("---\nprovider: google\n---\n")
    (d / "google" / "personal.md").write_text("---\nprovider: google\n---\n")
    (d / "slack.md").write_text("---\nprovider: slack\n---\n")
    (d / "google" / "Bad Name.md").write_text("x")
    return r


def test_empty(home, root):
    assert secrets.list(str(root)) == []
    assert secrets.list() == []


def test_fallback_only(home, root):
    secrets.set("vercel", "team-a", "v")
    secrets.set("google", "learnn", "v")
    (home / ".config/gilberto/secrets/vercel/notes.txt").write_text("x")
    (home / ".config/gilberto/secrets/vercel/BAD.env").write_text("x")
    assert secrets.list(str(root)) == [("google", "learnn"), ("vercel", "team-a")]


def test_keychain_and_fallback_union_dedup(kc, home, root):
    secrets.set("google", "learnn", "kc")  # keychain
    secrets.set("slack", "default", "kc")  # keychain, flat integration file
    secrets._write_file(secrets._path("google", "learnn"), "dup")  # same pair in fallback
    secrets._write_file(secrets._path("vercel", "team-a"), "file")
    assert secrets.list(str(root)) == [("google", "learnn"), ("slack", "default"), ("vercel", "team-a")]


def test_keychain_needs_integration_config(kc, home, root):
    secrets.set("github", "work", "kc")  # no anatomy/integrations entry: not discoverable
    assert secrets.list(str(root)) == []


def test_keychain_unavailable_fallback_only(home, root, monkeypatch):
    monkeypatch.setattr(secrets.shutil, "which", lambda n: "/bin/" + n)
    monkeypatch.setattr(secrets, "_run", Keychain(fail=True))
    secrets.set("google", "learnn", "v")  # falls back to file
    assert secrets.list(str(root)) == [("google", "learnn")]


def test_no_values_returned(home, root):
    secrets.set("google", "learnn", "SUPERSECRET")
    assert "SUPERSECRET" not in repr(secrets.list(str(root)))
