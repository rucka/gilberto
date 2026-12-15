"""Windows Task Scheduler counterpart of launchd.py: prepared task XML (inactive) -> registered when a process skill activates it."""
import os
import re
import subprocess

from .result import MechanicError

_START = re.compile(r"(<StartBoundary>\d{4}-\d\d-\d\dT)(\d\d):(\d\d)(:\d\d</StartBoundary>)")


def task_path(env, label):
    local = env.get("LOCALAPPDATA") or os.path.join(env.get("HOME", os.path.expanduser("~")), "AppData", "Local")
    return os.path.join(local, "gilberto", "tasks", f"{label}.xml")


def _schtasks(env, *args):
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, env={**os.environ, **env})


def registered(env, label):
    return _schtasks(env, "/Query", "/TN", label).returncode == 0


def _read(path, label):
    try:
        with open(path, encoding="utf-16") as f:
            xml = f.read()
        if f"<URI>\\{label}</URI>" not in xml:
            raise ValueError("label")
        return xml
    except Exception:
        raise MechanicError("INVALID_PLIST", path=path)


def _register(env, label, path, xml):
    """Create/replace the task from `xml` (enabled); the prepared file on disk keeps its inactive state."""
    tmp = f"{path}.active"
    try:
        with open(tmp, "w", encoding="utf-16", newline="") as f:
            f.write(xml.replace("<Enabled>false</Enabled>", "<Enabled>true</Enabled>"))
        r = _schtasks(env, "/Create", "/TN", label, "/XML", tmp, "/F")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if r.returncode != 0:
        raise MechanicError("SCHTASKS_FAILED", exit=r.returncode, stderr=r.stderr.strip())


def activate(env, label, res=None):
    """Register the prepared task iff not yet registered. `res` = a cadence result to merge."""
    path = task_path(env, label)
    if not os.path.isfile(path):
        return {"status": "skipped", "reason": "task-missing"}
    if registered(env, label):
        return res or {"status": "already-loaded"}
    _register(env, label, path, _read(path, label))
    return {**(res or {}), "status": "loaded"}


def reschedule(env, label, hour, minute):
    path = task_path(env, label)
    if not os.path.isfile(path):
        return None
    xml = _read(path, label)
    new = _START.sub(lambda m: f"{m.group(1)}{hour:02d}:{minute:02d}{m.group(4)}", xml, count=1)
    if new == xml:
        return None
    with open(path + ".tmp", "w", encoding="utf-16", newline="") as f:
        f.write(new)
    os.replace(path + ".tmp", path)
    if registered(env, label):
        _register(env, label, path, new)
    return {"status": "rescheduled", "time": f"{hour:02d}:{minute:02d}"}
