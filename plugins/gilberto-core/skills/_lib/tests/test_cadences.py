import os
import plistlib
import stat

import pytest

from _lib import cadences
from _lib.result import MechanicError

LABEL = "com.foomakers.gilberto.reflect-day"


def vault(tmp_path, body):
    (tmp_path / "anatomy").mkdir()
    (tmp_path / "anatomy" / "preferences.md").write_text("# P\n\n## Cadences\n\n" + body + "\n\n## Integrations\n\n- `reflect-day: 01:00`\n")
    return str(tmp_path)


@pytest.mark.parametrize("line", [
    "- `reflect-day: 21:30` — why",
    "- reflect-day: 21:30",
    "reflect-day: 21:30",
    "* `reflect-day: 21:30`",
    "- reflect-day: 21:30  ",
])
def test_daily_valid(tmp_path, line):
    assert cadences.daily(vault(tmp_path, line), "reflect-day", (22, 0)) == (21, 30)


@pytest.mark.parametrize("val", ["25:00", "7am", "12:60", "9:5", "24:00"])
def test_daily_invalid_default_and_logged(tmp_path, capsys, val):
    assert cadences.daily(vault(tmp_path, f"- `reflect-day: {val}`"), "reflect-day", (22, 0)) == (22, 0)
    assert "reflect-day" in capsys.readouterr().err


def test_daily_missing_file_section_key(tmp_path, capsys):
    assert cadences.daily(str(tmp_path), "reflect-day", (22, 0)) == (22, 0)
    assert capsys.readouterr().err
    assert cadences.daily(vault(tmp_path, "- `morning-briefing: 06:00`"), "reflect-day", (22, 0)) == (22, 0)
    (tmp_path / "anatomy" / "preferences.md").write_text("# P\n\n## Thresholds\n\n- `reflect-day: 21:00`\n")
    assert cadences.daily(str(tmp_path), "reflect-day", (22, 0)) == (22, 0)


def test_daily_no_prefix_match(tmp_path):
    assert cadences.daily(vault(tmp_path, "- `x-reflect-day: 05:00`\n- `reflect-day-x: 05:00`"), "reflect-day", (22, 0)) == (22, 0)


def test_daily_none_root(capsys):
    assert cadences.daily(None, "reflect-day", (22, 0)) == (22, 0)


# ---- apply ----

@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(cadences.sys, "platform", "darwin")
    home = tmp_path / "home"
    (home / "Library" / "LaunchAgents").mkdir(parents=True)
    root = tmp_path / "root"
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "launchctl.log"
    stub = bindir / "launchctl"
    stub.write_text(f'#!/bin/sh\necho "$@" >> {log}\ncase "$1" in print) exit ${{LC_PRINT:-0}};; bootout) exit ${{LC_FAIL_BOOTOUT:-0}};; bootstrap) exit ${{LC_FAIL_BOOTSTRAP:-0}};; esac\n')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    e = {"HOME": str(home), "GILBERTO_ROOT": str(root), "PATH": f"{bindir}:{os.environ['PATH']}"}
    return e, home / "Library" / "LaunchAgents" / f"{LABEL}.plist", root, log


def write_plist(path, label=LABEL, hour=22, minute=0):
    path.write_bytes(plistlib.dumps({"Label": label, "ProgramArguments": ["/bin/x", "-p"], "RunAtLoad": False,
                                     "StartCalendarInterval": {"Hour": hour, "Minute": minute}, "EnvironmentVariables": {"A": "b"}}))


def prefs(root, t):
    (root / "anatomy").mkdir(parents=True)
    (root / "anatomy" / "preferences.md").write_text(f"## Cadences\n\n- `reflect-day: {t}`\n")


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


def test_missing_plist(env):
    e, _, root, log = env
    prefs(root, "21:30")
    assert cadences.apply(e, LABEL, "reflect-day", (22, 0)) is None
    assert calls(log) == []


def test_changed_rewrite_and_reload(env):
    e, plist, root, log = env
    write_plist(plist)
    prefs(root, "21:30")
    assert cadences.apply(e, LABEL, "reflect-day", (22, 0)) == {"status": "rescheduled", "time": "21:30"}
    d = plistlib.loads(plist.read_bytes())
    assert d["StartCalendarInterval"] == {"Hour": 21, "Minute": 30}
    assert d["ProgramArguments"] == ["/bin/x", "-p"] and d["EnvironmentVariables"] == {"A": "b"} and d["RunAtLoad"] is False
    c = calls(log)
    assert c[0].startswith("print gui/") and c[1].startswith("bootout gui/") and c[2] == f"bootstrap gui/{os.getuid()} {plist}"


def test_equal_no_write_no_reload(env):
    e, plist, root, log = env
    write_plist(plist, hour=21, minute=30)
    before = plist.read_bytes()
    mtime = plist.stat().st_mtime_ns
    prefs(root, "21:30")
    assert cadences.apply(e, LABEL, "reflect-day", (22, 0)) is None
    assert plist.read_bytes() == before and plist.stat().st_mtime_ns == mtime
    assert calls(log) == []


def test_default_used_when_no_cadence(env):
    e, plist, root, log = env
    write_plist(plist, hour=3, minute=0)
    r = cadences.apply(e, LABEL, "reflect-day", (22, 0))
    assert r == {"status": "rescheduled", "time": "22:00"}


def test_self_job_deferred(env):
    e, plist, root, log = env
    write_plist(plist)
    prefs(root, "21:30")
    e["XPC_SERVICE_NAME"] = LABEL
    assert cadences.apply(e, LABEL, "reflect-day", (22, 0)) == {"status": "rescheduled", "time": "21:30", "reload": "deferred"}
    assert plistlib.loads(plist.read_bytes())["StartCalendarInterval"] == {"Hour": 21, "Minute": 30}
    assert all(not x.startswith(("bootout", "bootstrap")) for x in calls(log))


def test_not_loaded_rewrite_only(env):
    e, plist, root, log = env
    write_plist(plist)
    prefs(root, "21:30")
    e["LC_PRINT"] = "1"
    assert cadences.apply(e, LABEL, "reflect-day", (22, 0)) == {"status": "rescheduled", "time": "21:30"}
    assert len(calls(log)) == 1


@pytest.mark.parametrize("kind", ["foreign", "garbage"])
def test_invalid_plist_untouched(env, kind):
    e, plist, root, log = env
    prefs(root, "21:30")
    if kind == "foreign":
        write_plist(plist, label="com.other")
    else:
        plist.write_bytes(b"not a plist")
    before = plist.read_bytes()
    with pytest.raises(MechanicError) as ei:
        cadences.apply(e, LABEL, "reflect-day", (22, 0))
    assert ei.value.code == "INVALID_PLIST"
    assert plist.read_bytes() == before and calls(log) == []


@pytest.mark.parametrize("fail", ["bootout", "bootstrap"])
def test_launchctl_failure(env, fail):
    e, plist, root, log = env
    write_plist(plist)
    prefs(root, "21:30")
    e[f"LC_FAIL_{fail.upper()}"] = "5"
    with pytest.raises(MechanicError) as ei:
        cadences.apply(e, LABEL, "reflect-day", (22, 0))
    assert ei.value.code == "LAUNCHCTL_FAILED"
    verbs = [x.split()[0] for x in calls(log)]
    assert verbs == (["print", "bootout"] if fail == "bootout" else ["print", "bootout", "bootstrap"])
