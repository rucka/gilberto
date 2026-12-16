"""Linux systemd user-unit counterpart of launchd.py: prepared units (inactive) -> enabled when a process skill activates them."""
import os
import re
import subprocess

from .atomic_write import atomic_write
from .result import MechanicError

_CALENDAR = re.compile(r"^OnCalendar=.*$", re.M)


def unit_dir(env):
    cfg = env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".config")
    return os.path.join(cfg, "systemd", "user")


def _masked(path):
    return os.path.islink(path) and os.path.realpath(path) == os.path.realpath(os.devnull)


def trigger(env, label):
    """Path of the prepared .timer/.path unit for `label`, or None."""
    for ext in ("timer", "path"):
        p = os.path.join(unit_dir(env), f"{label}.{ext}")
        if os.path.isfile(p) or _masked(p):
            return p
    return None


def prepared(env, label):
    return trigger(env, label) is not None


def _systemctl(env, *args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, env={**os.environ, **env})


def _run(env, *args):
    r = _systemctl(env, *args)
    if r.returncode != 0:
        raise MechanicError("SYSTEMCTL_FAILED", exit=r.returncode, stderr=r.stderr.strip())


def _read(path, label):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if f"# gilberto-owned: {label}\n" not in text:
            raise ValueError("label")
        return text
    except Exception:
        raise MechanicError("INVALID_PLIST", path=path)


def activate(env, label, res=None):
    """daemon-reload + enable --now the prepared trigger unit. `res` = a cadence result to merge."""
    path = trigger(env, label)
    if path is None:
        return {"status": "skipped", "reason": "unit-missing"}
    if _masked(path) or _masked(os.path.join(unit_dir(env), f"{label}.service")):
        return {"status": "skipped", "reason": "disabled"}
    _read(path, label)
    name = os.path.basename(path)
    state = _systemctl(env, "is-enabled", name).stdout.strip()
    if state == "masked":
        return {"status": "skipped", "reason": "disabled"}
    if state == "enabled":
        return res or {"status": "already-loaded"}
    _run(env, "daemon-reload")
    _run(env, "enable", "--now", name)
    return {**(res or {}), "status": "loaded"}


def reschedule(env, label, hour, minute):
    path = os.path.join(unit_dir(env), f"{label}.timer")
    if _masked(path) or _masked(os.path.join(unit_dir(env), f"{label}.service")) or not os.path.isfile(path):
        return None
    text = _read(path, label)
    new = _CALENDAR.sub(f"OnCalendar=*-*-* {hour:02d}:{minute:02d}:00", text, count=1)
    if new == text:
        return None
    atomic_write(path, new)
    name = os.path.basename(path)
    if _systemctl(env, "is-enabled", name).stdout.strip() == "enabled":
        _run(env, "daemon-reload")
        _run(env, "restart", name)
    return {"status": "rescheduled", "time": f"{hour:02d}:{minute:02d}"}
