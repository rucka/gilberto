#!/usr/bin/env python3
"""Idempotent first-run activation: load the morning-briefing launchd job iff gilberto-process-surface is installed."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import launchd, result  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

LABEL = "com.foomakers.gilberto.morning-briefing"
SKILL = "gilberto-process-surface"


def activate(env):
    return launchd.activate(env, LABEL, SKILL)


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
