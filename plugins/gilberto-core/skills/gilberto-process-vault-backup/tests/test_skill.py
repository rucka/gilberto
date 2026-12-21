import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CORE = SKILL.parents[1]
TEXT = (SKILL / "SKILL.md").read_text()
COMMANDS = ("configure", "run", "status", "list", "restore", "schedule", "unschedule")


def test_frontmatter_and_plugin_registration():
    assert re.match(r"---\nname: gilberto-process-vault-backup\ndescription: .+\n---\n", TEXT)
    skills = json.loads((CORE / ".claude-plugin/plugin.json").read_text())["skills"]
    assert "./skills/gilberto-process-vault-backup" in skills


def test_skill_documents_every_script_command_and_the_safety_rules():
    for cmd in COMMANDS:
        assert f"`{cmd}" in TEXT or f"| `{cmd}" in TEXT or f"**{cmd}**" in TEXT, cmd
    for phrase in ("_ingest", "excluded", "--confirm", "_pre-restore", "AUTO_WRITE_REQUIRED", "auto_write: [backup]", "utility-secrets-import", "RESTORE_TARGET_REFUSED", "no encryption"):
        assert phrase in TEXT or phrase in TEXT.lower(), phrase


def test_gilberto_routes_backup_and_setup_restore():
    gilberto = (SKILL.parent / "gilberto/SKILL.md").read_text()
    assert "gilberto-process-vault-backup" in gilberto
    section = gilberto.split("## Setup restore")[1].split("## Bootstrap")[0]
    assert section.index("Bootstrap") < section.index("restore --kind") < section.index("utility-secrets-import")
    assert "one" in section and "confirmation" in section and "scheduling" in section
    step = section.split("restore --kind")[1].split("3.")[0]
    assert "--snapshot" in step and "--plan-token" in step and "--confirm" in step
    assert "same preview" in step and "plan_token" in step


def test_eval_covers_restore_and_the_fresh_setup_flow():
    mine = (SKILL / "gilberto-process-vault-backup.eval.yaml").read_text()
    assert "kind: trigger" in mine and "restore-preview-then-confirm" in mine
    assert "setup-restore" in (SKILL.parent / "gilberto/gilberto.eval.yaml").read_text()


def test_real_process_backup_and_restore_roundtrip(tmp_path):
    """The shipped script.py as a subprocess: configure, run, restore on a fresh machine."""
    vault, sync, fresh = tmp_path / "vault", tmp_path / "sync", tmp_path / "fresh"
    for rel, data in (("anatomy/anatomy.md", b"types"), ("_ingest/drop.pdf", b"%PDF drop"), ("notes/a.md", b"alpha")):
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_bytes(data)
    env = {**os.environ, "GILBERTO_ROOT": str(vault), "HOME": str(tmp_path)}

    def run(*args):
        p = subprocess.run([sys.executable, str(SKILL / "script.py"), *args], env=env, capture_output=True, text=True, timeout=60)
        return p.returncode, json.loads(p.stdout)

    assert run("configure", "--kind", "local", "--target", str(sync))[0] == 0
    code, out = run("run")
    assert code == 0 and out["results"][0]["status"] == "ok"
    code, prev = run("restore", "--kind", "local", "--target", str(sync), "--into", str(fresh))
    assert prev["status"] == "preview" and not fresh.exists()
    code, done = run("restore", "--kind", "local", "--target", str(sync), "--into", str(fresh), "--snapshot", prev["snapshot"], "--plan-token", prev["plan_token"], "--confirm")
    assert code == 0 and done["status"] == "restored"
    assert (fresh / "_ingest/drop.pdf").read_bytes() == b"%PDF drop"
    assert (fresh / "notes/a.md").read_bytes() == b"alpha"


def test_recovery_instructions_preserve_nonempty_staging():
    text = (SKILL / 'SKILL.md').read_text()
    assert 'non-empty staging directory' in text
    assert 'outside the vault' in text
    assert 'same machine and account' in text
