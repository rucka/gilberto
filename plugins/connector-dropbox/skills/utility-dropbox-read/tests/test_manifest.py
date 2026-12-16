import json
from pathlib import Path


def test_marketplace_exposes_one_dropbox_reader():
    root = Path(__file__).resolve().parents[5]
    marketplace = json.loads((root / ".claude-plugin/marketplace.json").read_text())
    entries = [p for p in marketplace["plugins"] if p["name"] == "connector-dropbox"]
    assert [p["source"] for p in entries] == ["./plugins/connector-dropbox"]
    plugin = root / entries[0]["source"]
    manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text())
    assert manifest["name"] == "connector-dropbox"
    assert manifest["gilberto"]["kind"] == "connector"
    assert manifest["skills"] == ["./skills/utility-dropbox-read", "./skills/utility-dropbox-backup"]
    assert all(f"name: {Path(s).name}\n" in (plugin / s / "SKILL.md").read_text() for s in manifest["skills"])
