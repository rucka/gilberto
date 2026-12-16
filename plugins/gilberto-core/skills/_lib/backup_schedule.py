"""OS job for the unattended backup: launchd (macOS), systemd user timer or cron (Linux), Task Scheduler (Windows).
The job runs `python script.py run --root R --unattended`; no assistant, no model call. Removable. Reuses the prepared-artifact
formats and activators of `launchd`, `systemd`, `cron`, `taskscheduler` so loading and status stay uniform."""
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape

from . import cron, launchd, systemd, taskscheduler
from .atomic_write import atomic_write
from .result import MechanicError

LABEL = "com.foomakers.gilberto.backup"
_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def parse_time(value):
    m = _TIME.fullmatch(value or "")
    if not m:
        raise MechanicError("INVALID_TIME", input=value, reason="use HH:MM (24h)")
    return int(m[1]), int(m[2])


def _home(env):
    return env.get("HOME", os.path.expanduser("~"))


def command(script, root, env):
    """Job argv through a stable launcher in ~/.gilberto: it finds the newest installed script, so a plugin update never breaks the job."""
    launcher = os.path.join(_home(env), ".gilberto", "backup-launcher.py")
    os.makedirs(os.path.dirname(launcher), exist_ok=True)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "backup_launcher.py"), encoding="utf-8") as f:
        atomic_write(launcher, f.read())
    return [sys.executable, launcher, os.path.abspath(script), "run", "--root", root, "--unattended"]


def _plist(env):
    return os.path.join(_home(env), "Library", "LaunchAgents", f"{LABEL}.plist")


def _write(path, text, encoding="utf-8"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if encoding == "utf-8":
        atomic_write(path, text)
    else:
        with open(path, "w", encoding=encoding, newline="") as f:
            f.write(text)


def _unit_quote(argv):
    """systemd ExecStart words: quoted, with `\\`, `"`, `%` (specifier) and `$` (variable) escaped."""
    esc = lambda a: a.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return " ".join(f'"{esc(a)}"' for a in argv)


def _xml(argv, h, m):
    cmd, args = argv[0], subprocess.list2cmdline(argv[1:])
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        f"  <RegistrationInfo><URI>\\{LABEL}</URI></RegistrationInfo>\n"
        f"  <Triggers><CalendarTrigger><StartBoundary>2026-01-01T{h:02d}:{m:02d}:00</StartBoundary><Enabled>true</Enabled>"
        "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger></Triggers>\n"
        "  <Settings><Enabled>false</Enabled><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>"
        "<StartWhenAvailable>true</StartWhenAvailable><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries></Settings>\n"
        f"  <Actions Context=\"Author\"><Exec><Command>{escape(cmd)}</Command><Arguments>{escape(args)}</Arguments></Exec></Actions>\n</Task>\n"
    )


def _systemd_ok():
    return bool(shutil.which("systemctl"))


def install(env, argv, hour, minute):
    """Replace any previous job, write the artifact for this OS and activate it. -> {status, backend, time}."""
    remove(env)
    time = f"{hour:02d}:{minute:02d}"
    if sys.platform == "darwin":
        data = {
            "Label": LABEL, "ProgramArguments": argv, "RunAtLoad": False,
            "StartCalendarInterval": {"Hour": hour, "Minute": minute},
            "StandardErrorPath": os.path.join(_home(env), "Library", "Logs", "gilberto-backup.log"),
        }
        os.makedirs(os.path.dirname(_plist(env)), exist_ok=True)
        atomic_write(_plist(env), plistlib.dumps(data).decode("utf-8"))
        domain = f"gui/{os.getuid()}"
        r = launchd._launchctl(env, "bootstrap", domain, _plist(env))
        if r.returncode != 0:
            raise MechanicError("LAUNCHCTL_FAILED", exit=r.returncode, stderr=r.stderr.strip())
        return {"status": "loaded", "backend": "launchd", "time": time}
    if sys.platform == "win32":
        _write(taskscheduler.task_path(env, LABEL), _xml(argv, hour, minute), "utf-16")
        return {**taskscheduler.activate(env, LABEL), "backend": "taskscheduler", "time": time}
    if sys.platform.startswith("linux"):
        if _systemd_ok():
            d = systemd.unit_dir(env)
            own = f"# gilberto-owned: {LABEL}\n"
            _write(os.path.join(d, f"{LABEL}.service"), f"{own}[Unit]\nDescription=Gilberto vault backup\n\n[Service]\nType=oneshot\nExecStart={_unit_quote(argv)}\n")
            _write(os.path.join(d, f"{LABEL}.timer"), f"{own}[Unit]\nDescription=Gilberto vault backup schedule\n\n[Timer]\nOnCalendar=*-*-* {hour:02d}:{minute:02d}:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n")
            return {**systemd.activate(env, LABEL), "backend": "systemd", "time": time}
        line = f"{minute} {hour} * * * {shlex.join(argv).replace('%', chr(92) + '%')}\n"
        _write(cron.fragment_path(env, LABEL), f"# BEGIN gilberto {LABEL}\n{line}# END gilberto {LABEL}\n")
        return {**cron.activate(env, LABEL), "backend": "cron", "time": time}
    raise MechanicError("UNSUPPORTED_PLATFORM", platform=sys.platform)


def _rm(path):
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def remove(env):
    """Unload and delete the job, idempotent. -> {status: removed|absent}."""
    gone = False
    if sys.platform == "darwin":
        if os.path.isfile(_plist(env)):
            launchd._launchctl(env, "bootout", f"gui/{os.getuid()}/{LABEL}")
        gone = _rm(_plist(env))
    elif sys.platform == "win32":
        path = taskscheduler.task_path(env, LABEL)
        if taskscheduler.registered(env, LABEL):
            taskscheduler._schtasks(env, "/Delete", "/TN", LABEL, "/F")
            gone = True
        gone = _rm(path) or gone
    elif sys.platform.startswith("linux"):
        d = systemd.unit_dir(env)
        if os.path.isfile(os.path.join(d, f"{LABEL}.timer")):
            systemd._systemctl(env, "disable", "--now", f"{LABEL}.timer")
        gone = _rm(os.path.join(d, f"{LABEL}.timer"))
        gone = _rm(os.path.join(d, f"{LABEL}.service")) or gone
        if gone:
            systemd._systemctl(env, "daemon-reload")
        frag = cron.fragment_path(env, LABEL)
        if os.path.isfile(frag):
            if os.path.exists(f"{frag}.active"):
                cur = cron._current(env)
                new = cron._block_re(LABEL).sub("", cur)
                if new != cur:
                    cron._install(env, new)
            gone = _rm(frag) or gone
            _rm(f"{frag}.active")
    return {"status": "removed" if gone else "absent"}
