import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PLUGIN_DIR = ROOT / "plugins" / "gilberto-core"
PLUGIN_JSON = PLUGIN_DIR / ".claude-plugin" / "plugin.json"
MARKETPLACE_JSON = ROOT / ".claude-plugin" / "marketplace.json"


def load(path):
    return json.loads(path.read_text())


def test_plugin_json_fields():
    p = load(PLUGIN_JSON)
    assert p["name"] == "gilberto-core"
    assert "version" not in p  # unpinned: tracks the commit (ADL 2026-11-02-release-process)
    assert p["description"].strip()


@pytest.mark.parametrize("name", ["gilberto-core", "connector-slack", "connector-notion"])
def test_marketplace_json_fields(name):
    m = load(MARKETPLACE_JSON)
    assert m["name"].strip()
    assert m["owner"]["name"].strip()
    entries = [e for e in m["plugins"] if e["name"] == name]
    assert len(entries) == 1
    assert entries[0]["source"] == f"./plugins/{name}"


@pytest.mark.parametrize("provider", ["slack", "notion"])
def test_connector_exposes_only_the_reader(provider):
    plugin = ROOT / "plugins" / f"connector-{provider}"
    manifest = load(plugin / ".claude-plugin" / "plugin.json")
    assert manifest["name"] == f"connector-{provider}"
    assert "version" not in manifest
    assert manifest["gilberto"] == {"kind": "connector"}
    assert manifest["skills"] == [f"./skills/utility-{provider}-read"]
    assert (plugin / manifest["skills"][0] / "SKILL.md").is_file()
    assert (plugin / manifest["skills"][0] / "script.py").is_file()
    assert unlisted_skills(plugin) == []


def test_marketplace_name_matches_plugin_and_source_exists():
    entry = next(e for e in load(MARKETPLACE_JSON)["plugins"] if e["name"] == "gilberto-core")
    assert entry["name"] == load(PLUGIN_JSON)["name"]
    assert (ROOT / entry["source"]).is_dir()


def test_plugins_not_pnpm_workspace():
    ws = (ROOT / "pnpm-workspace.yaml").read_text()
    assert "plugins" not in ws


@pytest.mark.skipif(shutil.which("claude") is None, reason="claude CLI absent")
@pytest.mark.parametrize("target", [ROOT, PLUGIN_DIR])
def test_claude_plugin_validate(target):
    r = subprocess.run(["claude", "plugin", "validate", str(target)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def unlisted_skills(plugin_dir):
    listed = {Path(s).name for s in load(plugin_dir / ".claude-plugin" / "plugin.json")["skills"]}
    on_disk = {p.parent.name for p in (plugin_dir / "skills").glob("*/SKILL.md")}
    return sorted(on_disk - listed)


def test_every_skill_dir_listed_in_plugin_json():
    assert unlisted_skills(PLUGIN_DIR) == []


def test_unlisted_skill_detected_in_isolated_copy(tmp_path):
    copy = tmp_path / "gilberto-core"
    (copy / ".claude-plugin").mkdir(parents=True)
    (copy / "skills").mkdir()
    for d in (PLUGIN_DIR / "skills").glob("*/SKILL.md"):
        (copy / "skills" / d.parent.name).mkdir()
        (copy / "skills" / d.parent.name / "SKILL.md").write_text("x")
    p = load(PLUGIN_JSON)
    p["skills"] = [s for s in p["skills"] if not s.endswith("gilberto-process-capture")]
    (copy / ".claude-plugin" / "plugin.json").write_text(json.dumps(p))
    assert unlisted_skills(copy) == ["gilberto-process-capture"]
