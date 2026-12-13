import pytest
from promote_helpers import args, put, tree


@pytest.fixture
def split_vault(pvault, mod):
    put(pvault, "anatomy/preferences.md", "# P\n\n## Thresholds\n\n- `index-max-entries: 2` — x\n")
    for e in ("a1", "a2", "b1"):
        put(pvault, f"intelligence/big/tg/{e}.md")
    mod._load("gilberto-capability-intelligence-refresh-index")._run([], {"GILBERTO_ROOT": str(pvault)})
    return pvault


def test_r0_1_entity_equal_source_rejected_tree_unchanged(promote, split_vault):
    assert (split_vault / "intelligence/big/tg/tg.md").is_file()
    before = tree(split_vault)
    code, out, _ = promote(*args(topic="big", source="tg", entity="tg"))
    assert code == 1 and out["errors"][0]["code"] == "ENTITY_NOT_FOUND" and out["written"] == []
    assert tree(split_vault) == before
    assert not (split_vault / "intelligence/big/tg/tg/tg.md").exists()


def test_r0_1_control_real_entity_in_split_source_promotes(promote, split_vault):
    code, out, _ = promote(*args(topic="big", source="tg", entity="a1"))
    assert code == 0 and out["errors"] == []
    assert (split_vault / "intelligence/big/tg/a1/a1.md").is_file()
    assert not (split_vault / "intelligence/big/tg/a1.md").exists()
