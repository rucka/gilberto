import importlib.util
import json
import os

from archive_helpers import SKILLS, args


def _promote(avault):
    spec = importlib.util.spec_from_file_location("vp", os.path.join(SKILLS, "mechanic-vault-promote", "script.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.main(["--path=intelligence/health/acme/e1.md"], {"GILBERTO_ROOT": str(avault)}) == 0


def test_promoted_same_input_skipped(archive, avault, snap):
    assert archive(*args())[0] == 0
    _promote(avault)
    before = snap(avault)
    code, out, err = archive(*args())
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == ["intelligence/health/acme/e1/e1.md"] and not out["written"]
    assert "skipped (idempotent)" in err
    assert snap(avault) == before
    assert not (avault / "intelligence/health/acme/e1.md").exists()


def test_promoted_different_content_conflicts(archive, avault, snap):
    assert archive(*args())[0] == 0
    _promote(avault)
    before = snap(avault)
    code, out, _ = archive(*args(frontmatter=json.dumps({"type": "intelligence-note", "extra": "y"})))
    assert code == 1 and out["errors"][0]["code"] == "CONFLICT" and out["errors"][0]["path"] == "intelligence/health/acme/e1/e1.md"
    assert snap(avault) == before
