import importlib.util
import os
import stat
import sys
from pathlib import Path

import pytest

from _lib import cadences, launchd
from _lib.result import MechanicError

SKILLS = Path(__file__).resolve().parents[2]
LABEL, SKILL = "com.foomakers.gilberto.reflect-day", "gilberto-process-reflect"

XML = (
    '<?xml version="1.0" encoding="UTF-16"?>\n<Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
    "<RegistrationInfo><URI>\\{label}</URI></RegistrationInfo>"
    "<Triggers><CalendarTrigger><StartBoundary>2000-01-01T{hh}:{mm}:00</StartBoundary></CalendarTrigger></Triggers>"
    "<Settings><Enabled>false</Enabled></Settings></Task>\n"
)


def load(skill):
    spec = importlib.util.spec_from_file_location(f"act_{skill}", SKILLS / skill / "activate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls.log"
    sh = bindir / "schtasks"
    sh.write_text(
        f'#!/bin/sh\necho "$@" >> "{log}"\nc=$1\nwhile [ $# -gt 0 ]; do [ "$1" = /XML ] && cp "$2" "{tmp_path}/registered.xml"; shift; done\n'
        f'[ "$c" = /Query ] && [ -f "{tmp_path}/loaded" ] && exit 0\n[ "$c" = /Query ] && exit 1\n'
        f'[ "$c" = /Create ] && touch "{tmp_path}/loaded"\nexit ${{ST_FAIL:-0}}\n'
    )
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC)
    local = tmp_path / "Local App Data"
    (local / "gilberto" / "tasks").mkdir(parents=True)
    root = tmp_path / "my vault"
    (root / "anatomy").mkdir(parents=True)
    skills = tmp_path / "plugins"
    return {"HOME": str(tmp_path), "LOCALAPPDATA": str(local), "GILBERTO_ROOT": str(root), "GILBERTO_SKILLS_DIR": str(skills),
            "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "_log": log, "_tmp": tmp_path}


def calls(env):
    return Path(env["_log"]).read_text().splitlines() if Path(env["_log"]).exists() else []


def task(env, hh="22", mm="00", label=LABEL):
    p = Path(env["LOCALAPPDATA"]) / "gilberto" / "tasks" / f"{label}.xml"
    p.write_text(XML.format(label=label, hh=hh, mm=mm), encoding="utf-16")
    return p


def install_skill(env, skill=SKILL):
    (Path(env["GILBERTO_SKILLS_DIR"]) / "p" / "skills" / skill).mkdir(parents=True)


def prefs(env, t):
    (Path(env["GILBERTO_ROOT"]) / "anatomy" / "preferences.md").write_text(f"## Cadences\n\n- `reflect-day: {t}`\n")


def test_activate_registers_enabled_once_idempotent(env):
    install_skill(env)
    task(env)
    assert launchd.activate(env, LABEL, SKILL) == {"status": "loaded"}
    create = [c for c in calls(env) if c.startswith("/Create")]
    assert len(create) == 1 and f"/TN {LABEL}" in create[0] and create[0].endswith("/F") and "Local App Data" in create[0]
    reg = (Path(env["_tmp"]) / "registered.xml").read_text(encoding="utf-16")
    assert "<Enabled>true</Enabled>" in reg and "<Enabled>false</Enabled>" not in reg
    assert launchd.activate(env, LABEL, SKILL) == {"status": "already-loaded"}
    assert len([c for c in calls(env) if c.startswith("/Create")]) == 1


def test_prepared_definition_stays_inactive_on_disk(env):
    install_skill(env)
    p = task(env)
    launchd.activate(env, LABEL, SKILL)
    assert "<Enabled>false</Enabled>" in p.read_text(encoding="utf-16")
    assert not list(p.parent.glob("*.active*"))


def test_skill_absent_or_definition_missing_skipped(env):
    task(env)
    assert launchd.activate(env, LABEL, SKILL)["reason"] == "skill-not-installed"
    install_skill(env)
    (Path(env["LOCALAPPDATA"]) / "gilberto" / "tasks" / f"{LABEL}.xml").unlink()
    assert launchd.activate(env, LABEL, SKILL) == {"status": "skipped", "reason": "task-missing"}
    assert calls(env) == []


def test_schtasks_failure_is_mechanic_error(env):
    install_skill(env)
    p = task(env)
    env["ST_FAIL"] = "5"
    with pytest.raises(MechanicError) as e:
        launchd.activate(env, LABEL, SKILL)
    assert e.value.code == "SCHTASKS_FAILED"
    assert not list(p.parent.glob("*.active*"))


def test_unsupported_platform_unchanged(env, monkeypatch):
    install_skill(env)
    task(env)
    monkeypatch.setattr(sys, "platform", "freebsd")
    assert launchd.activate(env, LABEL, SKILL) == {"status": "skipped", "reason": "not-macos"}
    assert calls(env) == []


# ---- cadences ----

def test_cadence_change_rewrites_trigger_only(env):
    p = task(env)
    prefs(env, "21:30")
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) == {"status": "rescheduled", "time": "21:30"}
    t = p.read_text(encoding="utf-16")
    assert "T21:30:00</StartBoundary>" in t and "<Enabled>false</Enabled>" in t
    assert not any(c.startswith("/Create") for c in calls(env))  # not registered: no write


def test_cadence_change_reregisters_when_registered(env):
    p = task(env)
    install_skill(env)
    launchd.activate(env, LABEL, SKILL)
    prefs(env, "21:30")
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) == {"status": "rescheduled", "time": "21:30"}
    assert len([c for c in calls(env) if c.startswith("/Create")]) == 2
    assert "T21:30:00" in (Path(env["_tmp"]) / "registered.xml").read_text(encoding="utf-16")
    assert "<Enabled>true</Enabled>" in (Path(env["_tmp"]) / "registered.xml").read_text(encoding="utf-16")
    assert "<Enabled>false</Enabled>" in p.read_text(encoding="utf-16")


def test_cadence_equal_missing_and_foreign(env):
    prefs(env, "22:00")
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) is None  # missing
    p = task(env)
    before = p.read_bytes()
    assert cadences.apply(env, LABEL, "reflect-day", (22, 0)) is None  # equal
    assert p.read_bytes() == before
    p.write_text("garbage", encoding="utf-16")
    prefs(env, "21:00")
    with pytest.raises(MechanicError) as e:
        cadences.apply(env, LABEL, "reflect-day", (22, 0))
    assert e.value.code == "INVALID_PLIST"


# ---- process-skill activate scripts ----

@pytest.mark.parametrize("skill,label,key", [
    ("gilberto-process-reflect", "com.foomakers.gilberto.reflect-day", "reflect-day"),
    ("gilberto-process-surface", "com.foomakers.gilberto.morning-briefing", "morning-briefing"),
])
def test_skill_activate_win32_applies_cadence_then_loads(env, skill, label, key):
    m = load(skill)
    install_skill(env, skill)
    task(env, label=label)
    (Path(env["GILBERTO_ROOT"]) / "anatomy" / "preferences.md").write_text(f"## Cadences\n\n- `{key}: 06:15`\n")
    assert m.activate(env) == {"status": "loaded", "time": "06:15"}
    assert "T06:15:00" in (Path(env["_tmp"]) / "registered.xml").read_text(encoding="utf-16")
    assert m.activate(env) == {"status": "already-loaded"}


def test_ingest_activate_win32_polls(env):
    m = load("gilberto-process-ingest")
    install_skill(env, "gilberto-process-ingest")
    task(env, label="com.foomakers.gilberto.ingest")
    assert m.activate(env) == {"status": "loaded"}
    assert m.activate(env) == {"status": "already-loaded"}
