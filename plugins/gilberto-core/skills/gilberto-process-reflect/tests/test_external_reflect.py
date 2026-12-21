import json
import os
import subprocess
import sys

import pytest

from rf_helpers import DAY, E1, E2, SCRIPT

DATE = "2026-03-05"
CONFIG = "anatomy/playbooks/reflect/day/external-sources.md"
LOCAL = f"Read [[{E1}]] and [[{E2}]]."
ITEM = {"id": "m1", "revision": "1", "url": "https://example.test/items/1", "text": "synthetic input"}


def source(id="work", **extra):
    return {"id": id, "adapter": "local-intake", "profile": "fixture", **extra}


def configure(root, *sources):
    (root / CONFIG).write_text(f'---\nevent: "day"\nexternal_sources: {json.dumps(sources)}\n---\n')


def intake(root, id="work", items=None, profile="fixture"):
    p = root / "journal" / "external-inbox" / DATE / f"{id}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"profile": profile, "items": [ITEM] if items is None else items}))
    return p


def analysis(tmp_path, entries):
    p = tmp_path / "external.json"
    p.write_text(json.dumps(entries))
    return f"--external-analysis-file={p}"


def analyzed(entry, text="Discussed launch"):
    return {"fingerprint": entry["fingerprint"], "happened": [{"text": text, "item_ids": ["m1"]}], "decided": [], "open": []}


def test_external_roundtrip_replay_and_preserve_manual(rf_run, rf_vault, narrative, tmp_path):
    rf_run("day", "prepare")
    note = rf_vault / DAY
    note.write_text(note.read_text().replace("## Summary\n", "## Summary\n\nManual summary.  \n"))
    with note.open("a") as f:
        f.write("\n## Journal\n\nManual journal.  \n")
    configure(rf_vault, source())
    intake(rf_vault)
    code, prepared = rf_run("day", "prepare")
    assert code == 0 and prepared["journal"] == "Manual journal."
    entry = prepared["externalSources"][0]
    assert entry["analysis_skill"] == "default" and entry["items"] == [ITEM]
    code, written = rf_run("day", "write", narrative(LOCAL), analysis(tmp_path, {"work": analyzed(entry)}))
    assert code == 0 and DAY in written["written"]
    saved = note.read_bytes()
    assert b"Manual summary.  " in saved and b"Manual journal.  " in saved
    assert b"Discussed launch" in saved and ITEM["url"].encode() in saved
    assert b"synthetic input" not in saved and LOCAL.encode() in saved
    assert rf_run("day", "prepare")[1]["unchanged"] is True
    assert DAY not in rf_run("day", "write")[1]["written"]
    assert note.read_bytes() == saved


@pytest.mark.parametrize("sources", [
    [source(), source()],
    [source(command="echo never")],
    [source(adapter="shell")],
    [source(analysis_skill="../script")],
    [source(group="shared", analysis_skill="first"), source("other", group="shared", analysis_skill="second")],
])
def test_bad_config_does_not_create_day(sources, rf_run, rf_vault):
    configure(rf_vault, *sources)
    code, out = rf_run("day", "prepare")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_EXTERNAL_CONFIG"
    assert not (rf_vault / DAY).exists()


def test_explicit_missing_skill_never_defaults_or_exposes_data(rf_run, rf_vault):
    configure(rf_vault, source(analysis_skill="custom-review"))
    intake(rf_vault)
    code, out = rf_run("day", "prepare")
    assert code == 0
    assert out["externalSources"] == [{"id": "work", "status": "ANALYSIS_SKILL_MISSING"}]
    assert "synthetic input" not in json.dumps(out)


def test_partial_missing_intake_preserves_old_block_and_accepts_other_source(rf_run, rf_vault, narrative, tmp_path):
    configure(rf_vault, source(), source("other"))
    lost = intake(rf_vault)
    intake(rf_vault, "other")
    out = rf_run("day", "prepare")[1]
    rf_run("day", "write", narrative(LOCAL), analysis(tmp_path, {
        e["id"]: analyzed(e, "Initial " + e["id"]) for e in out["externalSources"]}))
    lost.unlink()
    intake(rf_vault, "other", [{**ITEM, "revision": "2"}])
    out = rf_run("day", "prepare")[1]
    assert not out["unchanged"]
    by_id = {e["id"]: e for e in out["externalSources"]}
    assert by_id["work"]["status"] == "EXTERNAL_INPUT_MISSING"
    rf_run("day", "write", analysis(tmp_path, {"other": analyzed(by_id["other"], "Updated second")}))
    latest = (rf_vault / DAY).read_text()
    assert "Initial work" in latest and "Initial other" not in latest and "Updated second" in latest


def test_stale_analysis_and_unverified_citations_not_written(rf_run, rf_vault, narrative, tmp_path):
    configure(rf_vault, source())
    intake(rf_vault)
    old = rf_run("day", "prepare")[1]["externalSources"][0]
    intake(rf_vault, items=[{**ITEM, "revision": "2"}])
    _, out = rf_run("day", "write", narrative(LOCAL), analysis(tmp_path, {"work": analyzed(old)}))
    assert "work: EXTERNAL_ANALYSIS_STALE" in out["skipped"]
    current = rf_run("day", "prepare")[1]["externalSources"][0]
    bad = analyzed(current)
    bad["happened"][0]["item_ids"] = ["unknown"]
    _, out = rf_run("day", "write", analysis(tmp_path, {"work": bad}))
    assert "work: INVALID_EXTERNAL_ANALYSIS" in out["skipped"]
    assert "Discussed launch" not in (rf_vault / DAY).read_text()


def test_group_selects_approved_skill_without_running_script(rf_run, rf_vault, rf_skills):
    configure(rf_vault, source(group="team", analysis_skill="custom-review"), source("other", group="team"))
    for key in ("work", "other"):
        intake(rf_vault, key)
    skill = rf_skills / "x/skills/custom-review"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: custom-review\n---\n")
    (skill / "script.py").write_text("raise SystemExit('must never be run')\n")
    assert [e["status"] for e in rf_run("day", "prepare")[1]["externalSources"]] == ["ANALYSIS_SKILL_INVALID"] * 2
    (skill / "SKILL.md").write_text("---\nname: custom-review\nexternal_reflection_analysis: true\n---\n")
    entries = rf_run("day", "prepare")[1]["externalSources"]
    assert [e["analysis_skill"] for e in entries] == ["custom-review"] * 2
    assert [e["group"] for e in entries] == ["team"] * 2


@pytest.mark.parametrize("value", ["https://example.test/items/1?token=synthetic-secret", "https://@example.test/items/1", "javascript:alert(0)"])
def test_noncanonical_urls_not_returned(value, rf_run, rf_vault):
    configure(rf_vault, source())
    intake(rf_vault, items=[{**ITEM, "url": value}])
    code, out = rf_run("day", "prepare")
    assert code == 0 and out["externalSources"] == [{"id": "work", "status": "INVALID_EXTERNAL_INPUT"}]
    assert value not in json.dumps(out)


def test_wrong_profile_and_symlink_not_read(rf_run, rf_vault, tmp_path):
    configure(rf_vault, source())
    f = intake(rf_vault, profile="other")
    out = rf_run("day", "prepare")[1]
    assert out["externalSources"][0]["status"] == "INVALID_EXTERNAL_INPUT"
    outside = tmp_path / "outside.json"
    f.rename(outside)
    f.symlink_to(outside)
    out = rf_run("day", "prepare")[1]
    assert out["externalSources"][0]["status"] == "INVALID_EXTERNAL_INPUT"
    assert "synthetic input" not in json.dumps(out)


def test_scheduled_environment_cli_entrypoint(rf_vault, rf_skills, tmp_path):
    """Same prepare/write program used by the existing unattended reflect skill."""
    configure(rf_vault, source())
    intake(rf_vault)
    env = {**os.environ, "GILBERTO_ROOT": str(rf_vault), "GILBERTO_SKILLS_DIR": str(rf_skills),
           "GILBERTO_NOW": f"{DATE}T22:00:00", "GILBERTO_UNATTENDED": "1", "STUB_ENTITIES": ""}
    def run(step, *args):
        p = subprocess.run([sys.executable, str(SCRIPT), "day", step, *args], env=env, text=True, capture_output=True, check=True)
        return json.loads(p.stdout)

    prepared = run("prepare")
    assert prepared["date"] == DATE
    written = run("write", analysis(tmp_path, {"work": analyzed(prepared["externalSources"][0])}))
    assert DAY in written["written"]
    assert b"Discussed launch" in (rf_vault / DAY).read_bytes()
    assert run("prepare")["unchanged"]
