"""Linux cron fallback of launchd.py: prepared fragment (inactive) -> marked block merged into the user crontab on activation."""
import os
import re
import subprocess

from .atomic_write import atomic_write
from .result import MechanicError

_DAILY = re.compile(r"^\d+ \d+( \* \* \* )", re.M)


def fragment_path(env, label):
    cfg = env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".config")
    return os.path.join(cfg, "gilberto", "scheduler", f"{label}.cron")


def prepared(env, label):
    return os.path.isfile(fragment_path(env, label))


def _crontab(env, *args, text=None):
    return subprocess.run(["crontab", *args], capture_output=True, text=True, input=text, env={**os.environ, **env})


def _current(env):
    r = _crontab(env, "-l")
    if r.returncode == 0:
        return r.stdout
    if "no crontab" in r.stderr.lower():
        return ""
    raise MechanicError("CRONTAB_FAILED", exit=r.returncode, stderr=r.stderr.strip())


def _install(env, text):
    r = _crontab(env, "-", text=text)
    if r.returncode != 0:
        raise MechanicError("CRONTAB_FAILED", exit=r.returncode, stderr=r.stderr.strip())


def _block_re(label):
    k = re.escape(label)
    return re.compile(rf"^# BEGIN gilberto {k}\n.*?^# END gilberto {k}\n", re.M | re.S)


def _read(path, label):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if not _block_re(label).search(text):
            raise ValueError("label")
        return text
    except Exception:
        raise MechanicError("INVALID_PLIST", path=path)


def activate(env, label, res=None):
    """Merge the prepared block into the user crontab once; a block the user removed afterwards is never re-added."""
    path = fragment_path(env, label)
    if not os.path.isfile(path):
        return {"status": "skipped", "reason": "unit-missing"}
    block = _read(path, label)
    cur = _current(env)
    if _block_re(label).search(cur):
        return res or {"status": "already-loaded"}
    if f"# BEGIN gilberto {label}\n" in cur:
        raise MechanicError("FOREIGN_CRONTAB", label=label)
    if os.path.exists(f"{path}.active"):
        return {"status": "skipped", "reason": "disabled"}
    _install(env, cur + ("" if cur.endswith("\n") or not cur else "\n") + block)
    atomic_write(f"{path}.active", "")
    return {**(res or {}), "status": "loaded"}


def reschedule(env, label, hour, minute):
    path = fragment_path(env, label)
    if not os.path.isfile(path):
        return None
    text = _read(path, label)
    new = _DAILY.sub(lambda m: f"{minute} {hour}{m.group(1)}", text, count=1)
    if new == text:
        return None
    atomic_write(path, new)
    cur = _current(env) if os.path.exists(f"{path}.active") else ""
    if _block_re(label).search(cur):
        _install(env, _block_re(label).sub(lambda _m: new, cur, count=1))
    return {"status": "rescheduled", "time": f"{hour:02d}:{minute:02d}"}
