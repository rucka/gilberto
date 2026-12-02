import json, os, plistlib, re, shutil, subprocess, sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
LABEL = "com.foomakers.gilberto.reflect-day"
KEY = "reflect-day"
SKILL_NAME = SKILL.name
DEF = "22:00"
NEW = "21:30"
H, M = int(NEW[:2]), int(NEW[3:])
DH, DM = int(DEF[:2]), int(DEF[3:])
STUB = (
    '#!/bin/sh\necho "$@" >> "$LC_LOG"\n'
    'case "$1" in\n'
    '  print) [ -f "$LC_STATE" ] && exit 0 || exit 113;;\n'
    '  bootout) rm -f "$LC_STATE"; exit ${LC_FAIL_BOOTOUT:-0};;\n'
    '  bootstrap) [ -n "$LC_FAIL_BOOTSTRAP" ] && exit $LC_FAIL_BOOTSTRAP; touch "$LC_STATE"; exit 0;;\n'
    'esac\nexit 0\n'
)


def load():
    import importlib.util
    spec = importlib.util.spec_from_file_location("cad_activate", SKILL / "activate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    sh = bindir / "launchctl"
    sh.write_text(STUB)
    sh.chmod(0o755)
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    (tmp_path / "plugins" / "p" / "skills" / SKILL_NAME).mkdir(parents=True)
    root = tmp_path / "vault"
    log, state = tmp_path / "lc.log", tmp_path / "lc.state"
    env = {"HOME": str(home), "GILBERTO_ROOT": str(root), "GILBERTO_SKILLS_DIR": str(tmp_path / "plugins"),
           "PATH": f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin", "LC_LOG": str(log), "LC_STATE": str(state)}
    return env, agents / f"{LABEL}.plist", root, log, state


def plist(path, h=DH, m=DM, label=LABEL):
    path.write_bytes(plistlib.dumps({"Label": label, "ProgramArguments": ["/bin/x", "-p"], "RunAtLoad": False,
                                     "StartCalendarInterval": {"Hour": h, "Minute": m}, "EnvironmentVariables": {"A": "b"}}))


def prefs(root, line):
    (root / "anatomy").mkdir(parents=True, exist_ok=True)
    (root / "anatomy" / "preferences.md").write_text(f"# P\n\n## Cadences\n\n{line}\n")


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


def act(env, capsys):
    capsys.readouterr()
    code = load().main([], env)
    return code, json.loads(capsys.readouterr().out)


def interval(path):
    return plistlib.loads(path.read_bytes())["StartCalendarInterval"]


def test_ac2_ac3_changed_loaded_reschedules_and_reloads(w, capsys):
    env, p, root, log, state = w
    plist(p)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}` — x")
    assert act(env, capsys) == (0, {"status": "rescheduled", "time": NEW})
    d = plistlib.loads(p.read_bytes())
    assert d["StartCalendarInterval"] == {"Hour": H, "Minute": M}
    assert d["ProgramArguments"] == ["/bin/x", "-p"] and d["EnvironmentVariables"] == {"A": "b"} and d["RunAtLoad"] is False
    verbs = [c.split()[0] for c in calls(log)]
    assert verbs.index("bootout") < verbs.index("bootstrap")
    assert f"bootstrap gui/{os.getuid()} {p}" in calls(log)


def test_ac4_equal_is_idempotent(w, capsys):
    env, p, root, log, state = w
    plist(p, H, M)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}`")
    before, mt = p.read_bytes(), p.stat().st_mtime_ns
    assert act(env, capsys) == (0, {"status": "already-loaded"})
    assert p.read_bytes() == before and p.stat().st_mtime_ns == mt
    assert not any(c.startswith(("bootout", "bootstrap")) for c in calls(log))


def test_ac5_self_job_defers_reload(w, capsys):
    env, p, root, log, state = w
    plist(p)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}`")
    env["XPC_SERVICE_NAME"] = LABEL
    assert act(env, capsys) == (0, {"status": "rescheduled", "time": NEW, "reload": "deferred"})
    assert interval(p) == {"Hour": H, "Minute": M}
    assert not any(c.startswith(("bootout", "bootstrap")) for c in calls(log))


def test_changed_not_loaded_rewrites_without_bootout(w, capsys):
    env, p, root, log, state = w
    plist(p)
    prefs(root, f"- `{KEY}: {NEW}`")
    code, out = act(env, capsys)
    assert code == 0 and out["status"] == "loaded" and out.get("time", NEW) == NEW
    assert interval(p) == {"Hour": H, "Minute": M}
    verbs = [c.split()[0] for c in calls(log)]
    assert "bootout" not in verbs and verbs.count("bootstrap") == 1
    assert f"bootstrap gui/{os.getuid()} {p}" in calls(log)


@pytest.mark.parametrize("xpc", [f"com.foomakers.gilberto.other-{KEY}", "0"])
def test_ac5_other_xpc_value_still_reloads(w, capsys, xpc):
    env, p, root, log, state = w
    plist(p)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}`")
    env["XPC_SERVICE_NAME"] = xpc
    assert act(env, capsys) == (0, {"status": "rescheduled", "time": NEW})
    verbs = [c.split()[0] for c in calls(log)]
    assert verbs.index("bootout") < verbs.index("bootstrap")


def test_not_installed_skips_despite_cadence_change(w, capsys):
    env, p, root, log, state = w
    shutil.rmtree(Path(env["GILBERTO_SKILLS_DIR"]) / "p" / "skills" / SKILL_NAME)
    plist(p)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}`")
    before = p.read_bytes()
    assert act(env, capsys) == (0, {"status": "skipped", "reason": "skill-not-installed"})
    assert p.read_bytes() == before and calls(log) == []


def test_no_cadence_line_keeps_default_unchanged(w, capsys):
    env, p, root, log, state = w
    plist(p)
    state.touch()
    before = p.read_bytes()
    assert act(env, capsys) == (0, {"status": "already-loaded"})
    assert p.read_bytes() == before


def _nocad(root, case):
    if case == "no-section":
        (root / "anatomy").mkdir(parents=True, exist_ok=True)
        (root / "anatomy" / "preferences.md").write_text("# P\n\n## Other\n\n- x\n")
    elif case == "no-line":
        (root / "anatomy").mkdir(parents=True, exist_ok=True)
        (root / "anatomy" / "preferences.md").write_text("# P\n\n## Cadences\n\n- `other-job: 05:00`\n")


@pytest.mark.parametrize("case", ["no-file", "no-root", "no-section", "no-line"])
def test_missing_cadence_applies_default_and_logs(w, capsys, case):
    env, p, root, log, state = w
    plist(p, 3, 3)
    state.touch()
    _nocad(root, case)
    if case == "no-root":
        env.pop("GILBERTO_ROOT")
    capsys.readouterr()
    code = load().main([], env)
    cap = capsys.readouterr()
    assert code == 0 and json.loads(cap.out) == {"status": "rescheduled", "time": DEF}
    assert interval(p) == {"Hour": DH, "Minute": DM}
    verbs = [c.split()[0] for c in calls(log)]
    assert verbs.index("bootout") < verbs.index("bootstrap")
    assert KEY in cap.err


def test_invalid_time_uses_default_and_logs(w, capsys):
    env, p, root, log, state = w
    plist(p, 3, 3)
    state.touch()
    prefs(root, f"- `{KEY}: 25:00`")
    capsys.readouterr()
    code = load().main([], env)
    cap = capsys.readouterr()
    assert code == 0 and json.loads(cap.out) == {"status": "rescheduled", "time": DEF}
    assert KEY in cap.err
    assert interval(p) == {"Hour": DH, "Minute": DM}


@pytest.mark.parametrize("kind", ["foreign", "garbage"])
def test_invalid_plist_errors_untouched(w, capsys, kind):
    env, p, root, log, state = w
    prefs(root, f"- `{KEY}: {NEW}`")
    state.touch()
    if kind == "foreign":
        plist(p, label="com.other")
    else:
        p.write_bytes(b"not a plist")
    before = p.read_bytes()
    capsys.readouterr()
    assert load().main([], env) == 1
    assert "INVALID_PLIST" in capsys.readouterr().out
    assert p.read_bytes() == before
    assert not any(c.startswith(("bootout", "bootstrap")) for c in calls(log))


@pytest.mark.parametrize("fail", ["BOOTOUT", "BOOTSTRAP"])
def test_launchctl_failure_reported(w, capsys, fail):
    env, p, root, log, state = w
    plist(p)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}`")
    env[f"LC_FAIL_{fail}"] = "5"
    capsys.readouterr()
    assert load().main([], env) == 1
    assert "LAUNCHCTL_FAILED" in capsys.readouterr().out


def test_plist_missing_and_non_macos_unchanged(w, capsys, monkeypatch):
    env, p, root, log, state = w
    prefs(root, f"- `{KEY}: {NEW}`")
    assert act(env, capsys) == (0, {"status": "skipped", "reason": "plist-missing"})
    plist(p)
    monkeypatch.setattr(sys, "platform", "linux")
    assert act(env, capsys) == (0, {"status": "skipped", "reason": "not-macos"})
    assert interval(p) == {"Hour": DH, "Minute": DM}


@pytest.mark.skipif(sys.platform != "darwin", reason="activation is macOS-only")
def test_subprocess_smoke_reschedules(w):
    env, p, root, log, state = w
    plist(p)
    state.touch()
    prefs(root, f"- `{KEY}: {NEW}`")
    r = subprocess.run([sys.executable, str(SKILL / "activate.py")], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"status": "rescheduled", "time": NEW}
    assert interval(p) == {"Hour": H, "Minute": M}


def test_skill_md_documents_cadence_outputs():
    t = (SKILL / "SKILL.md").read_text()
    m = re.search(r"^## Cadences\s*$(.*?)(?=^## |\Z)", t, re.S | re.M)
    assert m, "SKILL.md needs a '## Cadences' section"
    s = m.group(1)
    assert all(x in s for x in ("rescheduled", "deferred", "INVALID_PLIST", KEY))


ROOT = SKILL.parents[3]


def test_changeset_no_longer_says_wiring_pending():
    t = (ROOT / ".changeset" / "us-122-cadence-overrides.md").read_text()
    assert "pending" not in t.lower() and "activate" in t


def test_skills_reference_documents_cadence_outputs():
    t = (ROOT / "apps" / "website" / "content" / "docs" / "reference" / "skills.mdx").read_text()
    assert "rescheduled" in t and "deferred" in t


def test_equal_not_loaded_bootstraps_once_unchanged(w, capsys):
    env, p, root, log, state = w
    plist(p, H, M)
    prefs(root, f"- `{KEY}: {NEW}`")
    before, mt = p.read_bytes(), p.stat().st_mtime_ns
    assert act(env, capsys) == (0, {"status": "loaded"})
    verbs = [c.split()[0] for c in calls(log)]
    assert "bootout" not in verbs and verbs.count("bootstrap") == 1
    assert f"bootstrap gui/{os.getuid()} {p}" in calls(log)
    assert p.read_bytes() == before and p.stat().st_mtime_ns == mt
