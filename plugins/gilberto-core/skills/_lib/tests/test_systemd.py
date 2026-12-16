import os
import stat
from pathlib import Path

import pytest

from _lib import systemd
from _lib.result import MechanicError

LABEL = "com.foomakers.gilberto.reflect-day"
TIMER = f"{LABEL}.timer"
UNIT = f"# gilberto-owned: {LABEL}\n[Unit]\nDescription=x\n[Timer]\nOnCalendar=*-*-* 22:00:00\nPersistent=true\n[Install]\nWantedBy=timers.target\n"


@pytest.fixture
def env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    sh = bindir / "systemctl"
    sh.write_text(
        f'#!/bin/sh\necho "$@" >> "{tmp_path}/calls.log"\n'
        '[ -n "$SC_FAIL" ] && [ "$2" = "$SC_FAIL" ] && { echo boom >&2; exit 5; }\n'
        f'if [ "$2" = is-enabled ]; then cat "{tmp_path}/state" 2>/dev/null || echo disabled; '
        f'grep -qx enabled "{tmp_path}/state" 2>/dev/null; exit $?; fi\n'
        f'[ "$2" = enable ] && echo enabled > "{tmp_path}/state"\nexit 0\n'
    )
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC)
    units = tmp_path / ".config" / "systemd" / "user"
    units.mkdir(parents=True)
    return {"HOME": str(tmp_path), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "_tmp": tmp_path, "_units": units}


def calls(env):
    p = Path(env["_tmp"]) / "calls.log"
    return p.read_text().splitlines() if p.exists() else []


def unit(env, body=UNIT, name=TIMER):
    p = Path(env["_units"]) / name
    p.write_text(body)
    return p


def test_activate_reloads_enables_once_then_already_loaded(env):
    unit(env)
    assert systemd.activate(env, LABEL) == {"status": "loaded"}
    assert "--user daemon-reload" in calls(env) and f"--user enable --now {TIMER}" in calls(env)
    n = len(calls(env))
    assert systemd.activate(env, LABEL) == {"status": "already-loaded"}
    assert not any(c.startswith("--user enable") for c in calls(env)[n:])


def test_activate_merges_cadence_result(env):
    unit(env)
    assert systemd.activate(env, LABEL, {"status": "rescheduled", "time": "21:30"}) == {"status": "loaded", "time": "21:30"}


def test_masked_is_skipped_never_enabled(env):
    unit(env)
    (Path(env["_tmp"]) / "state").write_text("masked\n")
    assert systemd.activate(env, LABEL) == {"status": "skipped", "reason": "disabled"}
    assert not any("enable" in c.split()[1:2] or " enable " in c for c in calls(env))


def test_missing_unit_skipped(env):
    assert systemd.activate(env, LABEL) == {"status": "skipped", "reason": "unit-missing"}
    assert calls(env) == []


def test_systemctl_failure_is_mechanic_error(env):
    unit(env)
    env["SC_FAIL"] = "enable"
    with pytest.raises(MechanicError) as e:
        systemd.activate(env, LABEL)
    assert e.value.code == "SYSTEMCTL_FAILED"


def test_foreign_unit_refused(env):
    unit(env, "[Timer]\nOnCalendar=daily\n")
    with pytest.raises(MechanicError) as e:
        systemd.activate(env, LABEL)
    assert e.value.code == "INVALID_PLIST"
    assert calls(env) == []


def test_reschedule_rewrites_oncalendar_only_on_change(env):
    p = unit(env)
    assert systemd.reschedule(env, LABEL, 22, 0) is None
    assert p.read_text() == UNIT
    assert systemd.reschedule(env, LABEL, 21, 30) == {"status": "rescheduled", "time": "21:30"}
    assert "OnCalendar=*-*-* 21:30:00" in p.read_text() and "Persistent=true" in p.read_text()
    assert not any("reload" in c or "restart" in c for c in calls(env))  # not enabled: no reload


def test_reschedule_reloads_when_enabled(env):
    unit(env)
    systemd.activate(env, LABEL)
    systemd.reschedule(env, LABEL, 21, 30)
    assert calls(env)[-2:] == ["--user daemon-reload", f"--user restart {TIMER}"]


def test_reschedule_missing_or_foreign(env):
    assert systemd.reschedule(env, LABEL, 21, 0) is None
    unit(env, "garbage")
    with pytest.raises(MechanicError):
        systemd.reschedule(env, LABEL, 21, 0)


def test_ingest_path_unit_activates(env):
    label = "com.foomakers.gilberto.ingest"
    unit(env, f"# gilberto-owned: {label}\n[Path]\nPathModified=/x\n", f"{label}.path")
    assert systemd.activate(env, label) == {"status": "loaded"}
    assert f"--user enable --now {label}.path" in calls(env)
    assert systemd.reschedule(env, label, 1, 0) is None


def test_xdg_config_home(env, tmp_path):
    alt = tmp_path / "xdg"
    (alt / "systemd" / "user").mkdir(parents=True)
    (alt / "systemd" / "user" / TIMER).write_text(UNIT)
    assert systemd.activate({**env, "XDG_CONFIG_HOME": str(alt)}, LABEL) == {"status": "loaded"}


def test_real_mask_is_a_durable_opt_out(env):
    masked = Path(env["_units"]) / TIMER
    masked.symlink_to("/dev/null")
    assert systemd.prepared(env, LABEL)
    assert systemd.activate(env, LABEL) == {"status": "skipped", "reason": "disabled"}
    assert systemd.reschedule(env, LABEL, 21, 30) is None
    assert masked.is_symlink() and os.readlink(masked) == "/dev/null"
    assert calls(env) == []


def test_masked_service_is_not_activated_or_rescheduled(env):
    timer = unit(env)
    service = Path(env["_units"]) / f"{LABEL}.service"
    service.symlink_to("/dev/null")
    assert systemd.activate(env, LABEL) == {"status": "skipped", "reason": "disabled"}
    assert systemd.reschedule(env, LABEL, 21, 30) is None
    assert timer.read_text() == UNIT
    assert calls(env) == []
