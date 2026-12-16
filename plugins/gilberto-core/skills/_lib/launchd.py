"""Idempotent first-run launchd activation shared by process skills: load `label` iff `skill` is installed."""
import glob
import os
import subprocess
import sys

from . import linux, taskscheduler
from .result import MechanicError


def _installed(env, skill):
    base = env.get("GILBERTO_SKILLS_DIR") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".claude", "plugins")
    return bool(glob.glob(os.path.join(base, "**", "skills", skill), recursive=True))


def _launchctl(env, *args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, env={**os.environ, **env})


def activate(env, label, skill):
    if sys.platform not in ("darwin", "win32", "linux"):
        return {"status": "skipped", "reason": "not-macos"}
    if not _installed(env, skill):
        return {"status": "skipped", "reason": "skill-not-installed"}
    if sys.platform == "win32":
        return taskscheduler.activate(env, label)
    if sys.platform == "linux":
        return linux.activate(env, label)
    plist = os.path.join(env.get("HOME", os.path.expanduser("~")), "Library", "LaunchAgents", f"{label}.plist")
    if not os.path.isfile(plist):
        return {"status": "skipped", "reason": "plist-missing"}
    domain = f"gui/{os.getuid()}"
    if _launchctl(env, "print", f"{domain}/{label}").returncode == 0:
        return {"status": "already-loaded"}
    r = _launchctl(env, "bootstrap", domain, plist)
    if r.returncode != 0:
        raise MechanicError("LAUNCHCTL_FAILED", exit=r.returncode, stderr=r.stderr.strip())
    return {"status": "loaded"}
