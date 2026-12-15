import importlib.util
import json
import os
import plistlib
import stat
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("reflect_activate", HERE / "activate.py")
activate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(activate)
LABEL = "com.foomakers.gilberto.reflect-day"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log, state = tmp_path / "launchctl.log", tmp_path / "loaded"
    sh = bindir / "launchctl"
    sh.write_text(f'#!/bin/sh\necho "$@" >> {log}\ncase "$1" in print) [ -f {state} ] && exit 0 || exit 113;; bootstrap) touch {state}; exit 0;; esac\nexit 1\n')
    sh.chmod(sh.stat().st_mode | stat.S_IXUSR)
    home = tmp_path / "home"
    (home / "Library" / "LaunchAgents").mkdir(parents=True)
    return {"GILBERTO_SKILLS_DIR": str(tmp_path / "plugins"), "HOME": str(home), "PATH": f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin", "log": log}


def install(env, plist=True):
    (Path(env["GILBERTO_SKILLS_DIR"]) / "p" / "skills" / "gilberto-process-reflect").mkdir(parents=True)
    if plist:
        (Path(env["HOME"]) / "Library" / "LaunchAgents" / f"{LABEL}.plist").write_bytes(plistlib.dumps({"Label": LABEL, "StartCalendarInterval": {"Hour": 22, "Minute": 0}}))


def act(env, capsys):
    capsys.readouterr()
    code = activate.main([], {k: v for k, v in env.items() if k != "log"})
    return code, json.loads(capsys.readouterr().out)


def test_loads_then_already_loaded(env, capsys):
    install(env)
    assert act(env, capsys) == (0, {"status": "loaded"})
    assert act(env, capsys) == (0, {"status": "already-loaded"})
    assert sum(c.startswith("bootstrap") for c in env["log"].read_text().splitlines()) == 1


def test_skill_absent_skipped(env, capsys):
    assert act(env, capsys) == (0, {"status": "skipped", "reason": "skill-not-installed"})


def test_plist_missing_skipped(env, capsys):
    install(env, plist=False)
    assert act(env, capsys) == (0, {"status": "skipped", "reason": "plist-missing"})


def test_non_macos_skipped(env, capsys, monkeypatch):
    install(env)
    monkeypatch.setattr(sys, "platform", "freebsd")
    assert act(env, capsys) == (0, {"status": "skipped", "reason": "not-macos"})


def test_bootstrap_failure_reported(env, capsys):
    install(env)
    sh = Path(env["PATH"].split(os.pathsep)[0]) / "launchctl"
    sh.write_text("#!/bin/sh\ncase \"$1\" in print) exit 113;; *) exit 5;; esac\n")
    code, out = act(env, capsys)
    assert code == 1 and out["errors"][0]["code"] == "LAUNCHCTL_FAILED"
