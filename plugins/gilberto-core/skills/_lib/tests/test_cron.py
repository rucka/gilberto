import os
import stat
from pathlib import Path

import pytest

from _lib import cron
from _lib.result import MechanicError

LABEL = "com.foomakers.gilberto.reflect-day"
BLOCK = f"# BEGIN gilberto {LABEL}\n0 22 * * * GILBERTO_ROOT='/v' 'claude' -p '/gilberto-process-reflect day'\n# END gilberto {LABEL}\n"
OTHER = "com.foomakers.gilberto.ingest"
OTHER_BLOCK = f"# BEGIN gilberto {OTHER}\n*/5 * * * * true\n# END gilberto {OTHER}\n"


@pytest.fixture
def env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    sh = bindir / "crontab"
    sh.write_text(
        f'#!/bin/sh\necho "$@" >> "{tmp_path}/calls.log"\n'
        '[ -n "$CT_FAIL" ] && { echo boom >&2; exit 5; }\n'
        f'if [ "$1" = -l ]; then [ -f "{tmp_path}/crontab" ] || {{ echo "no crontab for u" >&2; exit 1; }}; cat "{tmp_path}/crontab"; exit 0; fi\n'
        f'[ "$1" = - ] && cat > "{tmp_path}/crontab"\nexit 0\n'
    )
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC)
    sched = tmp_path / ".config" / "gilberto" / "scheduler"
    sched.mkdir(parents=True)
    return {"HOME": str(tmp_path), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "_tmp": tmp_path, "_sched": sched}


def tab(env):
    p = Path(env["_tmp"]) / "crontab"
    return p.read_text() if p.exists() else None


def set_tab(env, text):
    (Path(env["_tmp"]) / "crontab").write_text(text)


def frag(env, body=BLOCK, label=LABEL):
    p = Path(env["_sched"]) / f"{label}.cron"
    p.write_text(body)
    return p


def test_activate_merges_block_keeping_foreign_lines_then_noop(env):
    frag(env)
    set_tab(env, "MAILTO=me\n0 1 * * * backup\n")
    assert cron.activate(env, LABEL) == {"status": "loaded"}
    assert tab(env) == "MAILTO=me\n0 1 * * * backup\n" + BLOCK
    assert cron.activate(env, LABEL) == {"status": "already-loaded"}
    assert tab(env) == "MAILTO=me\n0 1 * * * backup\n" + BLOCK


def test_activate_with_no_crontab_yet_and_cadence_result(env):
    frag(env)
    assert cron.activate(env, LABEL, {"status": "rescheduled", "time": "21:30"}) == {"status": "loaded", "time": "21:30"}
    assert tab(env) == BLOCK


def test_removed_block_is_disabled_never_readded(env):
    frag(env)
    cron.activate(env, LABEL)
    set_tab(env, "0 1 * * * backup\n")
    assert cron.activate(env, LABEL) == {"status": "skipped", "reason": "disabled"}
    assert tab(env) == "0 1 * * * backup\n"


def test_missing_fragment_skipped(env):
    assert cron.activate(env, LABEL) == {"status": "skipped", "reason": "unit-missing"}
    assert tab(env) is None


def test_crontab_failure_is_mechanic_error(env):
    frag(env)
    env["CT_FAIL"] = "1"
    with pytest.raises(MechanicError) as e:
        cron.activate(env, LABEL)
    assert e.value.code == "CRONTAB_FAILED"


def test_foreign_fragment_and_foreign_block_refused(env):
    frag(env, "0 22 * * * evil\n")
    with pytest.raises(MechanicError) as e:
        cron.activate(env, LABEL)
    assert e.value.code == "INVALID_PLIST"
    frag(env)
    set_tab(env, f"# BEGIN gilberto {LABEL}\n0 3 * * * foreign\n")  # no END: not ours
    with pytest.raises(MechanicError) as e:
        cron.activate(env, LABEL)
    assert e.value.code == "FOREIGN_CRONTAB"


def test_reschedule_rewrites_fragment_and_active_block_only_on_change(env):
    p = frag(env)
    assert cron.reschedule(env, LABEL, 22, 0) is None
    assert cron.reschedule(env, LABEL, 21, 30) == {"status": "rescheduled", "time": "21:30"}
    assert "\n30 21 * * * GILBERTO_ROOT" in p.read_text()
    assert tab(env) is None  # not activated: crontab untouched
    cron.activate(env, LABEL)
    set_tab(env, tab(env) + OTHER_BLOCK)
    cron.reschedule(env, LABEL, 20, 15)
    t = tab(env)
    assert "\n15 20 * * * GILBERTO_ROOT" in t and "30 21" not in t and t.endswith(OTHER_BLOCK)


def test_reschedule_does_not_readd_removed_block(env):
    frag(env)
    cron.activate(env, LABEL)
    set_tab(env, "0 1 * * * backup\n")
    cron.reschedule(env, LABEL, 21, 0)
    assert tab(env) == "0 1 * * * backup\n"


def test_reschedule_missing_or_foreign(env):
    assert cron.reschedule(env, LABEL, 21, 0) is None
    frag(env, "garbage\n")
    with pytest.raises(MechanicError):
        cron.reschedule(env, LABEL, 21, 0)


def test_ingest_fragment_not_rescheduled_by_cadence_shape(env):
    frag(env, OTHER_BLOCK, OTHER)
    assert cron.activate(env, OTHER) == {"status": "loaded"}
    assert cron.reschedule(env, OTHER, 1, 0) is None
