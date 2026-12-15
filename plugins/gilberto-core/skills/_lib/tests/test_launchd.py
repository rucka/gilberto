import os
import sys
from pathlib import Path

import pytest

from _lib import launchd
from _lib.result import MechanicError

LABEL, SKILL = "com.foomakers.gilberto.x", "gilberto-process-x"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls.log"
    sh = bindir / "launchctl"
    sh.write_text(f'#!/bin/sh\necho "$@" >> {log}\n[ "$1" = print ] && [ -f {tmp_path}/loaded ] && exit 0\n[ "$1" = print ] && exit 1\n[ "$1" = bootstrap ] && touch {tmp_path}/loaded\nexit 0\n')
    sh.chmod(0o755)
    (tmp_path / "Library" / "LaunchAgents").mkdir(parents=True)
    return {"HOME": str(tmp_path), "GILBERTO_SKILLS_DIR": str(tmp_path / "plugins"), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "_log": log}


def calls(env):
    return Path(env["_log"]).read_text().splitlines() if Path(env["_log"]).exists() else []


def prep(env, skill=True, plist=True):
    if skill:
        (Path(env["GILBERTO_SKILLS_DIR"]) / "p" / "skills" / SKILL).mkdir(parents=True)
    if plist:
        (Path(env["HOME"]) / "Library" / "LaunchAgents" / f"{LABEL}.plist").write_text("<plist/>")


def test_non_darwin(env, monkeypatch):
    prep(env)
    monkeypatch.setattr(sys, "platform", "freebsd")
    assert launchd.activate(env, LABEL, SKILL) == {"status": "skipped", "reason": "not-macos"}
    assert calls(env) == []


def test_skill_not_installed(env):
    prep(env, skill=False)
    assert launchd.activate(env, LABEL, SKILL)["reason"] == "skill-not-installed"
    assert calls(env) == []


def test_plist_missing(env):
    prep(env, plist=False)
    assert launchd.activate(env, LABEL, SKILL)["reason"] == "plist-missing"
    assert calls(env) == []


def test_loaded_then_already_loaded(env):
    prep(env)
    assert launchd.activate(env, LABEL, SKILL) == {"status": "loaded"}
    assert any(c.startswith(f"bootstrap gui/{os.getuid()} ") and c.endswith(f"{LABEL}.plist") for c in calls(env))
    assert launchd.activate(env, LABEL, SKILL) == {"status": "already-loaded"}
    assert sum(c.startswith("bootstrap") for c in calls(env)) == 1


def test_bootstrap_failure(env, tmp_path):
    prep(env)
    (tmp_path / "bin" / "launchctl").write_text("#!/bin/sh\nexit 5\n")
    with pytest.raises(MechanicError) as e:
        launchd.activate(env, LABEL, SKILL)
    assert e.value.code == "LAUNCHCTL_FAILED"
