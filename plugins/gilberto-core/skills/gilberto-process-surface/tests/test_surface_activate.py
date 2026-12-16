import importlib.util
import json
import os
import plistlib
import sys
from pathlib import Path

from surface_helpers import SKILL

LABEL = "com.foomakers.gilberto.morning-briefing"


def load():
    spec = importlib.util.spec_from_file_location("surface_activate", SKILL / "activate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mkenv(tmp_path, launchctl, skill=True, plist=True):
    bindir = tmp_path / "bin"
    bindir.mkdir(parents=True)
    log = tmp_path / "calls.log"
    sh = bindir / "launchctl"
    sh.write_text(launchctl.replace("LOG", str(log)).replace("FLAG", str(tmp_path / "loaded")))
    sh.chmod(0o755)
    agents = tmp_path / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    if plist:
        (agents / f"{LABEL}.plist").write_bytes(plistlib.dumps({"Label": LABEL, "StartCalendarInterval": {"Hour": 7, "Minute": 0}}))
    if skill:
        (tmp_path / "plugins" / "p" / "skills" / "gilberto-process-surface").mkdir(parents=True)
    env = {"HOME": str(tmp_path), "GILBERTO_SKILLS_DIR": str(tmp_path / "plugins"), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    return env, log


OK = '#!/bin/sh\necho "$@" >> LOG\n[ "$1" = print ] && { [ -f FLAG ] && exit 0 || exit 1; }\n[ "$1" = bootstrap ] && touch FLAG\nexit 0\n'


def act(mod, env, capsys, monkeypatch, platform="darwin"):
    monkeypatch.setattr(sys, "platform", platform)
    capsys.readouterr()
    code = mod.main([], env)
    return code, json.loads(capsys.readouterr().out)


def test_label_matches_cli_plist():
    src = next(Path(__file__).resolve().parents[5].glob("apps/cli/src/**/plists/morning-briefing.ts")).read_text()
    assert f'"{LABEL}"' in src.replace("'", '"')


def test_loaded_then_already_loaded(tmp_path, capsys, monkeypatch):
    env, log = mkenv(tmp_path, OK)
    mod = load()
    assert act(mod, env, capsys, monkeypatch) == (0, {"status": "loaded"})
    assert f"bootstrap gui/{os.getuid()} {tmp_path}/Library/LaunchAgents/{LABEL}.plist" in log.read_text().splitlines()
    assert act(mod, env, capsys, monkeypatch) == (0, {"status": "already-loaded"})


def test_skipped_reasons(tmp_path, capsys, monkeypatch):
    mod = load()
    env, _ = mkenv(tmp_path / "a", OK, skill=False)
    assert act(mod, env, capsys, monkeypatch)[1] == {"status": "skipped", "reason": "skill-not-installed"}
    env, _ = mkenv(tmp_path / "b", OK, plist=False)
    assert act(mod, env, capsys, monkeypatch)[1] == {"status": "skipped", "reason": "plist-missing"}
    env, _ = mkenv(tmp_path / "c", OK)
    assert act(mod, env, capsys, monkeypatch, "freebsd")[1] == {"status": "skipped", "reason": "not-macos"}


def test_launchctl_failure(tmp_path, capsys, monkeypatch):
    env, _ = mkenv(tmp_path, "#!/bin/sh\nexit 5\n")
    code, out = act(load(), env, capsys, monkeypatch)
    assert code == 1 and out["errors"][0]["code"] == "LAUNCHCTL_FAILED"
