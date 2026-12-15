import os
import plistlib
import re
import subprocess
import sys

from _lib import linux, result, taskscheduler
from _lib.atomic_write import atomic_write
from _lib.result import MechanicError

_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def daily(root, key, default):
    """Read `key: HH:MM` from anatomy/preferences.md > ## Cadences; default (+ stderr log) on any problem."""
    try:
        with open(os.path.join(root, "anatomy", "preferences.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, TypeError, UnicodeDecodeError):
        result.log(f"cadences: preferences unreadable, {key} default")
        return default
    k = re.escape(key)
    line_re = re.compile(rf"^(?:[-*][ \t]+)?(?:`{k}:[ \t]*(\S+?)`(?:[ \t].*)?|{k}:[ \t]*(\S+)[ \t]*)$")
    in_section = False
    for line in lines:
        if line.startswith("## "):
            in_section = line.strip() == "## Cadences"
        elif in_section:
            m = line_re.match(line.strip())
            if m:
                v = m.group(1) or m.group(2)
                t = _TIME.fullmatch(v)
                if t:
                    return int(t.group(1)), int(t.group(2))
                result.log(f"cadences: invalid time {v!r} for {key}, default")
                return default
    result.log(f"cadences: no {key} line, default")
    return default


def _launchctl(env, *args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, env={**os.environ, **env})


def apply(env, label, key, default):
    """Set plist StartCalendarInterval to the cadence; reload when changed and safe. None = nothing to do."""
    if sys.platform in ("win32", "linux"):
        h, m = daily(env.get("GILBERTO_ROOT"), key, default)
        return (taskscheduler if sys.platform == "win32" else linux).reschedule(env, label, h, m)
    home = env.get("HOME", os.path.expanduser("~"))
    path = os.path.join(home, "Library", "LaunchAgents", f"{label}.plist")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            data = plistlib.load(f)
        if not isinstance(data, dict) or data.get("Label") != label:
            raise ValueError("label")
    except Exception:
        raise MechanicError("INVALID_PLIST", path=path)
    h, m = daily(env.get("GILBERTO_ROOT"), key, default)
    cur = data.get("StartCalendarInterval")
    if isinstance(cur, dict) and cur.get("Hour") == h and cur.get("Minute") == m:
        return None
    data["StartCalendarInterval"] = {**(cur if isinstance(cur, dict) else {}), "Hour": h, "Minute": m}
    atomic_write(path, plistlib.dumps(data).decode("utf-8"))
    out = {"status": "rescheduled", "time": f"{h:02d}:{m:02d}"}
    domain = f"gui/{os.getuid()}"
    if _launchctl(env, "print", f"{domain}/{label}").returncode != 0:
        return out
    if env.get("XPC_SERVICE_NAME") == label:
        return {**out, "reload": "deferred"}
    for args in (("bootout", f"{domain}/{label}"), ("bootstrap", domain, path)):
        r = _launchctl(env, *args)
        if r.returncode != 0:
            raise MechanicError("LAUNCHCTL_FAILED", exit=r.returncode, stderr=r.stderr.strip())
    return out

