#!/usr/bin/env python3
"""Idempotent first-run activation: load the morning-briefing launchd job iff gilberto-process-surface is installed."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import cadences, launchd, linux, result, taskscheduler  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

LABEL = "com.foomakers.gilberto.morning-briefing"
SKILL = "gilberto-process-surface"
KEY = "morning-briefing"
DEFAULT = (7, 0)


def activate(env):
    if sys.platform not in ("darwin", "win32", "linux"):
        return {"status": "skipped", "reason": "not-macos"}
    if not launchd._installed(env, SKILL):
        return {"status": "skipped", "reason": "skill-not-installed"}
    if sys.platform == "win32":
        if not os.path.isfile(taskscheduler.task_path(env, LABEL)):
            return {"status": "skipped", "reason": "task-missing"}
        return taskscheduler.activate(env, LABEL, cadences.apply(env, LABEL, KEY, DEFAULT))
    if sys.platform == "linux":
        return linux.activate(env, LABEL, cadences.apply(env, LABEL, KEY, DEFAULT))
    plist = os.path.join(env.get("HOME", os.path.expanduser("~")), "Library", "LaunchAgents", f"{LABEL}.plist")
    if not os.path.isfile(plist):
        return {"status": "skipped", "reason": "plist-missing"}
    res = cadences.apply(env, LABEL, KEY, DEFAULT)
    domain = f"gui/{os.getuid()}"
    if launchd._launchctl(env, "print", f"{domain}/{LABEL}").returncode == 0:
        return res or {"status": "already-loaded"}
    r = launchd._launchctl(env, "bootstrap", domain, plist)
    if r.returncode != 0:
        raise MechanicError("LAUNCHCTL_FAILED", exit=r.returncode, stderr=r.stderr.strip())
    return {**(res or {}), "status": "loaded"}


def main(argv=None, env=None):
    env = os.environ if env is None else env
    try:
        out = activate(env)
    except MechanicError as e:
        result.log(f"error: {e.code}")
        result.emit("error", errors=[e.as_dict()])
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
