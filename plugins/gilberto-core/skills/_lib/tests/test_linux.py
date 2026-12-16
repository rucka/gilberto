import importlib.util
import os
import stat
import sys
from pathlib import Path

import pytest

from _lib import cadences, launchd, linux

SKILLS = Path(__file__).resolve().parents[2]
LABEL, SKILL = "com.foomakers.gilberto.reflect-day", "gilberto-process-reflect"
UNIT = f"# gilberto-owned: {LABEL}\n[Timer]\nOnCalendar=*-*-* 22:00:00\n[Install]\nWantedBy=timers.target\n"
BLOCK = f"# BEGIN gilberto {LABEL}\n0 22 * * * x\n# END gilberto {LABEL}\n"


def load(skill):
    spec = importlib.util.spec_from_file_location(f"act_{skill}", SKILLS / skill / "activate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in {
        "systemctl": f'#!/bin/sh\necho "systemctl $@" >> "{tmp_path}/calls.log"\n[ "$2" = is-enabled ] && {{ cat "{tmp_path}/state" 2>/dev/null || echo disabled; grep -qx enabled "{tmp_path}/state" 2>/dev/null; exit $?; }}\n[ "$2" = enable ] && echo enabled > "{tmp_path}/state"\nexit 0\n',
        "crontab": f'#!/bin/sh\necho "crontab $@" >> "{tmp_path}/calls.log"\nif [ "$1" = -l ]; then cat "{tmp_path}/crontab" 2>/dev/null || {{ echo "no crontab" >&2; exit 1; }}; exit 0; fi\ncat > "{tmp_path}/crontab"\n',
    }.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    root = tmp_path / "my vault"
    (root / "anatomy").mkdir(parents=True)
    (tmp_path / "plugins" / "p" / "skills").mkdir(parents=True)
    return {"HOME": str(tmp_path), "GILBERTO_ROOT": str(root), "GILBERTO_SKILLS_DIR": str(tmp_path / "plugins"),
            "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "_tmp": tmp_path}


def install_skill(env, skill=SKILL):
    (Path(env["GILBERTO_SKILLS_DIR"]) / "p" / "skills" / skill).mkdir(parents=True, exist_ok=True)


def unit(env, label=LABEL, ext="timer", body=UNIT):
    d = Path(env["HOME"]) / ".config" / "systemd" / "user"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{label}.{ext}").write_text(body)


def fragment(env, label=LABEL, body=BLOCK):
    d = Path(env["HOME"]) / ".config" / "gilberto" / "scheduler"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{label}.cron").write_text(body)


def prefs(env, key, t):
    (Path(env["GILBERTO_ROOT"]) / "anatomy" / "preferences.md").write_text(f"## Cadences\n\n- `{key}: {t}`\n")


def test_backend_prefers_prepared_systemd_then_cron(env):
    assert linux.backend(env, LABEL) is None
    fragment(env)
    assert linux.backend(env, LABEL).__name__.endswith("cron")
    unit(env)
    assert linux.backend(env, LABEL).__name__.endswith("systemd")


def test_launchd_activate_dispatches_to_systemd_or_cron(env):
    install_skill(env)
    unit(env)
    assert launchd.activate(env, LABEL, SKILL) == {"status": "loaded"}
    assert launchd.activate(env, LABEL, SKILL) == {"status": "already-loaded"}
    other = "com.foomakers.gilberto.ingest"
    install_skill(env, "gilberto-process-ingest")
    fragment(env, other, f"# BEGIN gilberto {other}\n*/5 * * * * x\n# END gilberto {other}\n")
    assert launchd.activate(env, other, "gilberto-process-ingest") == {"status": "loaded"}
    assert launchd.activate(env, other, "gilberto-process-ingest") == {"status": "already-loaded"}


def test_launchd_activate_linux_skips(env):
    assert launchd.activate(env, LABEL, SKILL) == {"status": "skipped", "reason": "skill-not-installed"}
    install_skill(env)
    assert launchd.activate(env, LABEL, SKILL) == {"status": "skipped", "reason": "unit-missing"}
    assert not (Path(env["_tmp"]) / "calls.log").exists()


def test_cadences_apply_linux_systemd_and_cron(env):
    unit(env)
    prefs(env, "reflect-day", "21:30")
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) == {"status": "rescheduled", "time": "21:30"}
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) is None
    other = "com.foomakers.gilberto.morning-briefing"
    fragment(env, other, f"# BEGIN gilberto {other}\n0 7 * * * x\n# END gilberto {other}\n")
    prefs(env, "morning-briefing", "06:15")
    assert cadences.apply(env, other, "morning-briefing", (7, 0)) == {"status": "rescheduled", "time": "06:15"}


def test_cadences_invalid_pref_falls_back_to_default(env):
    unit(env)
    prefs(env, "reflect-day", "25:99")
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) is None


@pytest.mark.parametrize("skill,label,key", [
    ("gilberto-process-reflect", "com.foomakers.gilberto.reflect-day", "reflect-day"),
    ("gilberto-process-surface", "com.foomakers.gilberto.morning-briefing", "morning-briefing"),
])
def test_skill_activate_linux_applies_cadence_then_loads(env, skill, label, key):
    m = load(skill)
    assert m.activate(env) == {"status": "skipped", "reason": "skill-not-installed"}
    install_skill(env, skill)
    assert m.activate(env) == {"status": "skipped", "reason": "unit-missing"}
    unit(env, label, body=UNIT.replace(LABEL, label))
    prefs(env, key, "06:15")
    assert m.activate(env) == {"status": "loaded", "time": "06:15"}
    assert m.activate(env) == {"status": "already-loaded"}


def test_masked_unit_reported_skipped_by_skill(env):
    m = load(SKILL)
    install_skill(env)
    unit(env)
    (Path(env["_tmp"]) / "state").write_text("masked\n")
    assert m.activate(env) == {"status": "skipped", "reason": "disabled"}


def test_ingest_activate_linux(env):
    m = load("gilberto-process-ingest")
    install_skill(env, "gilberto-process-ingest")
    unit(env, "com.foomakers.gilberto.ingest", "path", "# gilberto-owned: com.foomakers.gilberto.ingest\n[Path]\nPathModified=/x\n")
    assert m.activate(env) == {"status": "loaded"}
