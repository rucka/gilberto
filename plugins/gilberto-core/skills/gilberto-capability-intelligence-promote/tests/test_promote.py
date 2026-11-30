import pytest
from promote_helpers import ENTITY, args, tree

E = "intelligence/health/acme"


def test_ac1_moves_entity_and_refreshes(promote, pvault):
    code, out, _ = promote(*args())
    assert code == 0 and out["status"] == "ok" and out["errors"] == []
    assert not (pvault / f"{E}/e1.md").exists()
    moved = (pvault / f"{E}/e1/e1.md").read_text()
    assert moved.replace("updated: ", "").splitlines()[:3] == ENTITY.replace("updated: ", "").splitlines()[:3]
    assert moved.endswith("\n# E\n\nbody\n") and 'created: "2026-01-01"' in moved
    assert f"{E}/e1/e1.md" in out["written"]


def test_ac2_index_merged_with_promoted_link(promote, pvault):
    _, out, _ = promote(*args())
    assert "intelligence/health/health.md" in out["written"] and "intelligence/intelligence.md" in out["written"]
    assert "[[intelligence/health/acme/e1/e1|e1]]" in (pvault / "intelligence/health/health.md").read_text()


def test_ac4_rerun_already_promoted_idempotent(promote, pvault):
    promote(*args())
    before = tree(pvault)
    code, out, err = promote(*args())
    assert code == 0 and out["status"] == "skipped" and out["written"] == []
    assert f"{E}/e1/e1.md" in out["skipped"] and "intelligence/health/health.md" in out["skipped"]
    assert "already promoted" in err and "skipped (idempotent)" in err
    assert tree(pvault) == before


@pytest.mark.parametrize("over", [{"topic": "_uncategorized"}, {"source": "Bad"}, {"entity": "a/b"}, {"topic": "_x"}])
def test_invalid_slug(promote, pvault, over):
    before = tree(pvault)
    code, out, _ = promote(*args(**over))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_SLUG"
    assert tree(pvault) == before


def test_missing_args(promote):
    code, out, _ = promote("--topic=health")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_entity_not_found_no_refresh(promote, pvault):
    before = tree(pvault)
    code, out, _ = promote(*args(entity="nope"))
    assert code == 1 and out["errors"][0]["code"] == "ENTITY_NOT_FOUND"
    assert tree(pvault) == before and not (pvault / "intelligence/intelligence.md").exists()


def test_conflict_nothing_written(promote, pvault):
    (pvault / f"{E}/e1").mkdir()
    (pvault / f"{E}/e1/e1.md").write_text("other")
    before = tree(pvault)
    code, out, _ = promote(*args())
    assert code == 1 and out["errors"][0]["code"] == "CONFLICT"
    assert tree(pvault) == before


def test_sources_and_siblings_untouched(promote, pvault):
    before = tree(pvault)
    promote(*args())
    after = tree(pvault)
    for k in (f"{E}/_sources/e1.pdf", f"{E}/e2.md", f"{E}/p/p.md", "intelligence/_uncategorized/acme/u.md"):
        assert after[k] == before[k]


def test_promote_write_failure_no_refresh(promote, pvault, mod, monkeypatch):
    vp = mod._load("mechanic-vault-promote")
    from _lib.result import MechanicError

    def boom(argv, env):
        raise MechanicError("WRITE_FAILED", rolledBack=True)

    monkeypatch.setattr(mod, "_load", lambda name: vp if name == "mechanic-vault-promote" else pytest.fail("refresh must not run"))
    monkeypatch.setattr(vp, "_run", boom)
    before = tree(pvault)
    code, out, _ = promote(*args())
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED"
    assert tree(pvault) == before


def test_refresh_failure_keeps_promote(promote, pvault, mod, monkeypatch):
    ri = mod._load("gilberto-capability-intelligence-refresh-index")
    from _lib.result import MechanicError

    def boom(argv, env, prog=""):
        raise MechanicError("WRITE_FAILED", rolledBack=True)

    real = mod._load
    monkeypatch.setattr(mod, "_load", lambda name: ri if name != "mechanic-vault-promote" else real(name))
    monkeypatch.setattr(ri, "_run", boom)
    code, out, _ = promote(*args())
    assert code == 1 and out["status"] == "error" and out["errors"][0]["code"] == "WRITE_FAILED"
    assert f"{E}/e1/e1.md" in out["written"]
    assert (pvault / f"{E}/e1/e1.md").exists() and not (pvault / f"{E}/e1.md").exists()
