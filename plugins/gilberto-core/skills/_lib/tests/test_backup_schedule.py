import os
import plistlib
import subprocess
import sys

import pytest

from _lib import backup_schedule as bs
from _lib import cron, launchd, systemd, taskscheduler
from _lib.result import MechanicError

ARGV = ["/usr/bin/python3", "/skills/backup/script.py", "run", "--root", "/my vault", "--unattended"]


class Calls(list):
    def runner(self, returncode=0, stdout=""):
        def run(*args, **kw):
            self.append(args)
            return subprocess.CompletedProcess(args, returncode, stdout, "")

        return run


@pytest.fixture
def env(tmp_path):
    return {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg"), "LOCALAPPDATA": str(tmp_path / "local")}


def test_parse_time():
    assert bs.parse_time("02:30") == (2, 30)
    for bad in ("25:00", "2:30", "", None, "02:60"):
        with pytest.raises(MechanicError) as e:
            bs.parse_time(bad)
        assert e.value.code == "INVALID_TIME"


def test_command_runs_the_script_without_an_assistant():
    argv = bs.command("script.py", "/v")
    assert argv[1].endswith("script.py") and os.path.isabs(argv[1]) and argv[2:] == ["run", "--root", "/v", "--unattended"]
    assert "claude" not in " ".join(argv)


@pytest.mark.skipif(sys.platform == "win32", reason="posix uid")
def test_launchd_install_and_remove(monkeypatch, env):
    calls = Calls()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(launchd, "_launchctl", lambda e, *a: calls.runner()(*a))
    r = bs.install(env, ARGV, 2, 30)
    plist = os.path.join(env["HOME"], "Library", "LaunchAgents", f"{bs.LABEL}.plist")
    data = plistlib.load(open(plist, "rb"))
    assert data["ProgramArguments"] == ARGV and data["StartCalendarInterval"] == {"Hour": 2, "Minute": 30} and data["Label"] == bs.LABEL
    assert r == {"status": "loaded", "backend": "launchd", "time": "02:30"}
    assert any(c[0] == "bootstrap" for c in calls)
    assert bs.remove(env) == {"status": "removed"} and not os.path.exists(plist)
    assert any(c[0] == "bootout" for c in calls)
    assert bs.remove(env) == {"status": "absent"}


def test_launchd_failure_is_typed(monkeypatch, env):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(launchd, "_launchctl", lambda e, *a: subprocess.CompletedProcess(a, 5, "", "boom"))
    with pytest.raises(MechanicError) as e:
        bs.install(env, ARGV, 2, 0)
    assert e.value.code == "LAUNCHCTL_FAILED"


def test_systemd_install_and_remove(monkeypatch, env):
    calls = Calls()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(bs.shutil, "which", lambda n: "/bin/systemctl")
    monkeypatch.setattr(systemd, "_systemctl", lambda e, *a: calls.runner(stdout="disabled")(*a))
    r = bs.install(env, ARGV, 3, 5)
    d = systemd.unit_dir(env)
    timer = open(os.path.join(d, f"{bs.LABEL}.timer")).read()
    service = open(os.path.join(d, f"{bs.LABEL}.service")).read()
    assert "OnCalendar=*-*-* 03:05:00" in timer and f"# gilberto-owned: {bs.LABEL}\n" in timer
    assert '"/my vault"' in service and "ExecStart=" in service
    assert r["backend"] == "systemd" and r["status"] == "loaded" and r["time"] == "03:05"
    assert any(c[:2] == ("enable", "--now") for c in calls)
    assert bs.remove(env) == {"status": "removed"}
    assert not os.path.exists(os.path.join(d, f"{bs.LABEL}.timer")) and any(c[0] == "disable" for c in calls)


def test_cron_fallback_install_and_remove(monkeypatch, env):
    crontab = {"text": "MAILTO=me\n"}

    def fake(e, *args, text=None):
        if args == ("-l",):
            return subprocess.CompletedProcess(args, 0, crontab["text"], "")
        crontab["text"] = text
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(bs.shutil, "which", lambda n: None)
    monkeypatch.setattr(cron, "_crontab", fake)
    r = bs.install(env, ARGV, 4, 15)
    assert r["backend"] == "cron" and r["status"] == "loaded"
    assert "15 4 * * * " in crontab["text"] and "'/my vault'" in crontab["text"] and "MAILTO=me" in crontab["text"]
    assert bs.remove(env) == {"status": "removed"}
    assert crontab["text"] == "MAILTO=me\n"


def test_reinstall_replaces_the_previous_cron_block(monkeypatch, env):
    crontab = {"text": ""}

    def fake(e, *args, text=None):
        if args == ("-l",):
            return subprocess.CompletedProcess(args, 0, crontab["text"], "")
        crontab["text"] = text
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(bs.shutil, "which", lambda n: None)
    monkeypatch.setattr(cron, "_crontab", fake)
    bs.install(env, ARGV, 1, 0)
    bs.install(env, ARGV, 5, 0)
    assert crontab["text"].count("BEGIN gilberto") == 1 and "0 5 * * * " in crontab["text"]


def test_task_scheduler_install_and_remove(monkeypatch, env):
    state = {"registered": False}
    calls = Calls()

    def fake(e, *args):
        calls.append(args)
        if args[0] == "/Query":
            return subprocess.CompletedProcess(args, 0 if state["registered"] else 1, "", "")
        if args[0] == "/Create":
            state["registered"] = True
        if args[0] == "/Delete":
            state["registered"] = False
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(taskscheduler, "_schtasks", fake)
    r = bs.install(env, ARGV, 6, 45)
    xml = open(taskscheduler.task_path(env, bs.LABEL), encoding="utf-16").read()
    assert "T06:45:00" in xml and f"<URI>\\{bs.LABEL}</URI>" in xml and "IgnoreNew" in xml and "--unattended" in xml
    assert r["backend"] == "taskscheduler" and r["status"] == "loaded"
    assert bs.remove(env) == {"status": "removed"} and not os.path.exists(taskscheduler.task_path(env, bs.LABEL))
    assert any(c[0] == "/Delete" for c in calls)


def test_unsupported_platform(monkeypatch, env):
    monkeypatch.setattr(sys, "platform", "plan9")
    with pytest.raises(MechanicError) as e:
        bs.install(env, ARGV, 1, 0)
    assert e.value.code == "UNSUPPORTED_PLATFORM"
