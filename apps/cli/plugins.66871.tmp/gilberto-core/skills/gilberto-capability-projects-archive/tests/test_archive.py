import json
import re
import shutil
from datetime import date

import pytest
from projects_archive_helpers import args

TODAY = date.today().isoformat()


def test_ac1_places_entity_under_known_sub(archive, pvault):
    code, out, _ = archive(*args(frontmatter=json.dumps({"type": "projects-note", "tags": ["x"]})))
    assert code == 0 and out["status"] == "ok" and out["errors"] == [] and out["skipped"] == []
    text = (pvault / "projects/venture/e1.md").read_text()
    assert text.startswith(
        f'---\ntype: "projects-note"\ntopics: []\nsub: ["venture"]\ntags: ["x"]\ncreated: "{TODAY}"\nupdated: "{TODAY}"\n---\n'
    )
    assert "projects/venture/e1.md" in out["written"]
    assert not (pvault / "projects/venture/e1").exists()


def test_ac1_known_by_existing_folder(archive, pvault):
    (pvault / "projects/studio").mkdir()
    code, _, _ = archive(*args(sub="studio"))
    assert code == 0 and (pvault / "projects/studio/e1.md").is_file()


def test_ac2_classification_routes_sub(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="editorial"))
    assert code == 0 and "projects/editorial/e1.md" in out["written"]
    assert 'sub: ["editorial"]' in (pvault / "projects/editorial/e1.md").read_text()


def test_ac2_routing_is_data_driven(archive, pvault):
    (pvault / "anatomy/playbooks/projects/sources/agency.md").write_text('---\ntype: anatomy-sources\nclassifications: ["consulting"]\n---\n')
    code, out, _ = archive(*args(sub=None, classification="consulting"))
    assert code == 0 and "projects/agency/e1.md" in out["written"]


def test_ac2_explicit_sub_wins_over_classification(archive, pvault):
    code, out, _ = archive(*args(sub="personal", classification="editorial"))
    assert code == 0 and "projects/personal/e1.md" in out["written"]


def test_ac2_missing_routing_dir_is_no_known_subs(archive, pvault):
    shutil.rmtree(pvault / "anatomy/playbooks")
    code, out, _ = archive(*args(sub=None, classification="editorial"))
    assert code == 0 and "projects/_uncategorized/e1.md" in out["written"]


def test_ac3_idempotent(archive, pvault, snap):
    archive(*args())
    before = snap(pvault)
    code, out, err = archive(*args())
    assert code == 0 and out["status"] == "skipped" and out["written"] == []
    assert out["skipped"] == ["projects/venture/e1.md"] and "skipped (idempotent)" in err
    assert snap(pvault) == before


def test_ac3_idempotent_ignores_volatile_keys(archive, pvault, snap):
    archive(*args())
    note = pvault / "projects/venture/e1.md"
    note.write_text(re.sub(r'created: ".*"', 'created: "2000-01-01"', note.read_text()).replace("---\n\n#", 'original: "x"\n---\n\n#', 1))
    before = snap(pvault)
    code, out, _ = archive(*args())
    assert code == 0 and out["status"] == "skipped" and snap(pvault) == before


def test_ac3_conflict_different_frontmatter(archive, pvault, snap):
    archive(*args())
    before = snap(pvault)
    code, out, _ = archive(*args(frontmatter=json.dumps({"type": "projects-note", "tags": ["y"]})))
    assert code == 1 and out["errors"] == [{"code": "CONFLICT", "path": "projects/venture/e1.md"}]
    assert snap(pvault) == before


def test_ac3_conflict_edited_body(archive, pvault, snap):
    archive(*args())
    note = pvault / "projects/venture/e1.md"
    note.write_text(note.read_text() + "edited\n")
    before = snap(pvault)
    code, out, _ = archive(*args())
    assert code == 1 and out["errors"][0]["code"] == "CONFLICT" and snap(pvault) == before


def test_promoted_compared_no_flat_duplicate(archive, pvault, snap):
    archive(*args())
    flat = pvault / "projects/venture/e1.md"
    (pvault / "projects/venture/e1").mkdir()
    flat.rename(pvault / "projects/venture/e1/e1.md")
    before = snap(pvault)
    code, out, _ = archive(*args())
    assert code == 0 and out["skipped"] == ["projects/venture/e1/e1.md"] and snap(pvault) == before
    code, out, _ = archive(*args(frontmatter=json.dumps({"type": "projects-note", "tags": ["y"]})))
    assert code == 1 and out["errors"] == [{"code": "CONFLICT", "path": "projects/venture/e1/e1.md"}]
    assert not flat.exists()


@pytest.mark.parametrize("field", ["sub", "entity", "template"])
@pytest.mark.parametrize("bad", ["../x", "Up", "a b", "-x", "a" * 65, "x\n", "_uncategorized", "a/b"])
def test_invalid_slugs(archive, pvault, snap, field, bad):
    before = snap(pvault)
    code, out, _ = archive(*args(**{field: bad}))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_SLUG" and snap(pvault) == before


@pytest.mark.parametrize("fm", ["[]", "nope", json.dumps({"type": "bogus"}), json.dumps({"type": "projects-note", "bad key": 1})])
def test_invalid_frontmatter(archive, pvault, snap, fm):
    before = snap(pvault)
    code, out, _ = archive(*args(frontmatter=fm))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_FRONTMATTER" and snap(pvault) == before


def test_missing_template(archive, pvault, snap):
    before = snap(pvault)
    code, out, _ = archive(*args(template="nope"))
    assert code == 1 and out["errors"][0]["code"] == "TEMPLATE_NOT_FOUND" and snap(pvault) == before


def test_missing_args(archive):
    code, out, _ = archive("--sub=venture")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    code, out, _ = archive("--entity=e1")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_write_failure_rolls_back(archive, pvault, snap, monkeypatch):
    import _lib.atomic_write as aw

    before = snap(pvault)
    monkeypatch.setattr(aw, "atomic_write", lambda p, d: (_ for _ in ()).throw(OSError("full")))
    code, out, _ = archive(*args())
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and snap(pvault) == before
