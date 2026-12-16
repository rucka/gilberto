import importlib.util
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bootstrap", HERE / "script.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PILLARS = "".join(f'wrote dir="{d}"\n' for d in ["me", "pulse", "projects", "intelligence", "journey", "network"])
SEEDS = "".join(f'wrote file="anatomy/{f}.md"\n' for f in "anatomy gilberto topics plugins preferences a b c".split())
TRACE = f'{PILLARS}wrote dir="network/people"\nstep=skeleton decision=written target="/v"\n{SEEDS}merged-keys=a,b\nstep=launchd decision=skipped\n'
STDOUT = "plugins: none\n"

@pytest.fixture
def fake(monkeypatch):
    """fake(which=, npm=, version=, spawn=(code,out,err)) -> list of spawned argvs"""

    def setup(which=None, npm_version=None, version="0.1.0", result=(0, STDOUT, TRACE)):
        spawned = []
        monkeypatch.setattr(mod.shutil, "which", lambda n, path=None: which)

        def run(argv, **kw):
            s = lambda out="", code=0: SimpleNamespace(stdout=out, stderr="", returncode=code)
            if argv[-1] == "--version":
                return s(version)
            if argv[:3] == ["npm", "ls", "-g"]:
                return s(json.dumps({"dependencies": {"gilberto": {"version": npm_version}}} if npm_version else {}))
            if argv[:3] == ["npm", "prefix", "-g"]:
                return s("/np\n")
            spawned.append(argv)
            return s()

        monkeypatch.setattr(mod, "run", run)
        monkeypatch.setattr(mod, "spawn", lambda argv, env: (spawned.append(argv), result)[1])
        return spawned

    return setup


def test_ac1_no_cli_uses_npx(fake, capsys):
    sp = fake()
    assert mod.main(["--target-path=/v"], {}, "darwin") == 0
    assert sp[0][:3] == ["npx", "-y", "gilberto@>=0.1.0-0 <2"] and sp[0][3:5] == ["install", "/v"] and "--non-interactive" in sp[0]


def test_ac2_global_cli_direct(fake):
    sp = fake(which="/usr/bin/gilberto")
    assert mod.main(["--target-path=/v"], {}, "darwin") == 0
    assert sp[0][0] == "/usr/bin/gilberto" and "npx" not in sp[0]


def test_npm_global_fallback(fake):
    sp = fake(npm_version="1.2.3")
    mod.main([], {}, "darwin")
    assert sp[0][0] == "/np/bin/gilberto"


def test_ac3_version_below_range(fake, capsys):
    sp = fake(which="/g", version="0.0.9")
    assert mod.main([], {}, "darwin") == 64 and not sp
    assert "installed gilberto version 0.0.9 is below required >=0.1.0-0 <2; upgrade with `npm i -g 'gilberto@>=0.1.0-0 <2'` or rerun via `npx 'gilberto@>=0.1.0-0 <2'`" in capsys.readouterr().err
    sp = fake(which="/g", version="0.0.9")
    mod.main(["--confirm=npx"], {}, "darwin")
    assert sp[0][0] == "npx"


@pytest.mark.parametrize("v", ["0.1.0-pre.0", "0.1.0-rc.2", "0.1.0"])
def test_release_channels_in_range(fake, v):
    sp = fake(which="/g", version=v)
    mod.main([], {}, "darwin")
    assert sp[0][0] == "/g"


def test_version_above_range(fake):
    sp = fake(which="/g", version="2.0.0")
    assert mod.main([], {}, "darwin") == 64


def test_ac4_args_to_flags(fake):
    sp = fake(which="/g")
    mod.main(["--target-path=/a b", "--seed-topics=pulse=x", "--disable-hooks", "--disable-launchd"], {}, "darwin")
    assert sp[0] == ["/g", "install", "/a b", "--non-interactive", "-v", "--seed-topics=pulse=x", "--no-hooks", "--no-launchd"]


def test_ac4_defaults(fake):
    sp = fake(which="/g")
    mod.main([], {}, "darwin")
    assert sp[0] == ["/g", "install", "--non-interactive", "-v"]


def test_ac5_registry_unreachable(fake, capsys):
    fake(result=(1, "", "npm error code ENOTFOUND"))
    assert mod.main([], {}, "darwin") == 1
    assert "npm registry unreachable; install gilberto manually via the steps at" in capsys.readouterr().err


def test_ac6_summary(fake, capsys):
    fake(which="/g")
    assert mod.main([], {}, "darwin") == 0
    o = capsys.readouterr().out
    assert "vault: /v" in o and "pillars: 6" in o and "anatomy seeds: 8" in o and "hooks: merged" in o and "launchd: skipped" in o
    assert "wrote dir" not in o
    mod.main(["--verbose"], {}, "darwin")
    assert "wrote dir" in capsys.readouterr().out


def test_ac7_exit2_verbatim(fake, capsys):
    sp = fake(which="/g", result=(2, "", "vault exists; use upgrade\n"))
    assert mod.main([], {}, "darwin") == 2
    assert capsys.readouterr().err == "vault exists; use upgrade\n" and len(sp) == 1


@pytest.mark.parametrize("code", [1, 13, 28, 64, 65, 70, 130])
def test_known_exit_codes(fake, capsys, code):
    fake(which="/g", result=(code, "", "boom"))
    assert mod.main([], {}, "darwin") == code
    err = capsys.readouterr().err
    assert f"(exit {code})" in err and "boom" in err


def test_unknown_exit(fake, capsys):
    fake(which="/g", result=(7, "", "x"))
    assert mod.main([], {}, "darwin") == 7
    assert "unexpected CLI failure (exit 7)" in capsys.readouterr().err


def test_ac8_unsupported_host_injects(fake, capsys):
    sp = fake(which="/g")
    mod.main([], {}, "freebsd")
    assert "--no-launchd" in sp[0]
    assert "auto-injected --no-launchd" in capsys.readouterr().out


def test_linux_keeps_scheduler_step(fake, capsys):
    sp = fake(which="/g")
    mod.main([], {}, "linux")
    assert "--no-launchd" not in sp[0] and "auto-injected" not in capsys.readouterr().out


def test_ac8_explicit_no_note(fake, capsys):
    sp = fake(which="/g")
    mod.main(["--disable-launchd"], {}, "linux")
    assert sp[0].count("--no-launchd") == 1 and "auto-injected" not in capsys.readouterr().out


def test_ac10_local_bin_ignored(tmp_path, monkeypatch):
    local = tmp_path / "proj" / "node_modules" / ".bin"
    local.mkdir(parents=True)
    exe = local / "gilberto"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    env = {"PATH": f"{local}:/nonexistent"}
    monkeypatch.setenv("PATH", env["PATH"])
    monkeypatch.setattr(mod, "run", lambda argv, **kw: SimpleNamespace(stdout="{}", stderr="", returncode=0))
    cli = mod.detect(env)
    assert cli["source"] == "npx" and cli["argv"] == ["npx", "-y", "gilberto@>=0.1.0-0 <2"]


def test_no_fs_mutation(fake, tmp_path, monkeypatch):
    sp = fake(which="/g")
    monkeypatch.chdir(tmp_path)
    before = sorted(tmp_path.rglob("*"))
    mod.main(["--target-path=/v"], {}, "darwin")
    assert sorted(tmp_path.rglob("*")) == before


def test_skill_frontmatter_and_manifest():
    fm = (HERE / "SKILL.md").read_text().split("---")[1]
    kv = dict(l.split(": ", 1) for l in fm.strip().splitlines())
    assert kv["name"] == HERE.name == "gilberto"
    assert kv["description"] and kv["requires"] == "gilberto@>=0.1.0-0 <2"
    manifest = json.loads((HERE.parent.parent / ".claude-plugin" / "plugin.json").read_text())
    assert f"./skills/{kv['name']}" in manifest["skills"]
    assert "./skills/gilberto-process-vault-bootstrap" not in manifest["skills"]
    assert not (HERE.parent / "gilberto-process-vault-bootstrap").exists()
    # no pinned version: Claude Code falls back to the git SHA (ADL 2026-11-02-release-process)
    assert "version" not in manifest


# ---- Windows (#301) ----

def _args(**kw):
    return SimpleNamespace(**{"target_path": "C:\\My Vault\\Zoë", "seed_topics": None, "disable_hooks": False, "disable_launchd": False, **kw})


def test_win32_does_not_inject_no_launchd():
    flags, notes = mod.build_flags(_args(), "win32")
    assert "--no-launchd" not in flags and notes == []
    assert flags[:2] == ["install", "C:\\My Vault\\Zoë"]


def test_linux_wsl_does_not_inject_no_launchd():
    flags, notes = mod.build_flags(_args(), "linux")
    assert "--no-launchd" not in flags and notes == []
    flags, notes = mod.build_flags(_args(), "freebsd")
    assert "--no-launchd" in flags and notes == ["auto-injected --no-launchd (unsupported host)"]


def test_win32_npx_fallback_resolves_cmd_shim(fake, monkeypatch):
    fake()
    monkeypatch.setattr(mod.shutil, "which", lambda n, path=None: {"npx": "C:\\n\\npx.cmd"}.get(n))
    cli = mod.detect({"PATH": ""}, "win32")
    assert cli["argv"] == ["C:\\n\\npx.cmd", "-y", mod.SPEC] and cli["source"] == "npx"


def test_posix_npx_fallback_unchanged(fake, monkeypatch):
    fake()
    monkeypatch.setattr(mod.shutil, "which", lambda n, path=None: None)
    assert mod.detect({"PATH": ""}, "linux")["argv"] == ["npx", "-y", mod.SPEC]


def test_win32_which_hit_runs_resolved_cmd(fake, monkeypatch):
    fake(which="C:\\n\\gilberto.CMD")
    cli = mod.detect({"PATH": ""}, "win32")
    assert cli["argv"] == ["C:\\n\\gilberto.CMD"] and cli["source"] == "which"


def test_win32_npm_global_uses_cmd_shim_at_prefix(fake, monkeypatch):
    fake(npm_version="0.1.0")
    monkeypatch.setattr(mod.shutil, "which", lambda n, path=None: None)
    cli = mod.detect({"PATH": ""}, "win32")
    assert cli["argv"] == [mod.os.path.join("/np", "gilberto.cmd")] and cli["source"] == "npm-global"
    assert mod.detect({"PATH": ""}, "linux")["argv"] == [mod.os.path.join("/np", "bin", "gilberto")]


def test_win32_summary_reports_scheduler_state(fake, capsys):
    fake(result=(0, STDOUT, TRACE.replace("decision=skipped", "decision=installed")))
    assert mod.main(["--target-path=C:\\My Vault"], {}, "win32") == 0
    assert "launchd: installed" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["C:\\R&D", "C:\\a|b", "C:\\a^b", "C:\\%PATH%", "C:\\a<b"])
def test_win32_cmd_shim_rejects_cmd_metachar_args(fake, capsys, bad):
    spawned = fake(which="C:\\npm\\gilberto.cmd")
    assert mod.main([f"--target-path={bad}"], {}, "win32") == 64
    assert not [s for s in spawned if s[-1] != "--version"]
    assert "cmd.exe metacharacters" in capsys.readouterr().err


def test_win32_cmd_shim_rejects_seed_topics_metachar(fake):
    fake(which="C:\\npm\\gilberto.cmd")
    assert mod.main(["--seed-topics=a&b"], {}, "win32") == 64


def test_win32_cmd_shim_allows_spaces(fake):
    fake(which="C:\\npm\\gilberto.cmd")
    assert mod.main(["--target-path=C:\\My Vault"], {}, "win32") == 0
