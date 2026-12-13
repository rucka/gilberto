import pytest
from projects_archive_helpers import args

SRC = "anatomy/playbooks/projects/sources/venture.md"


def _assert_uncategorized(out, pvault):
    assert "projects/_uncategorized/e1.md" in out["written"]
    assert "projects/venture/e1.md" not in out["written"]
    assert not (pvault / "projects/venture/e1.md").exists()
    assert "sub: []" in (pvault / "projects/_uncategorized/e1.md").read_text()


@pytest.mark.parametrize("value", ["", '""'])
def test_empty_scalar_classifications_empty_classification_not_routed(archive, pvault, value):
    (pvault / SRC).write_text(f"---\ntype: anatomy-sources\nclassifications: {value}\n---\n")
    code, out, _ = archive(*args(sub=None, classification=""))
    assert code == 0
    _assert_uncategorized(out, pvault)


def test_empty_list_classifications_empty_classification_not_routed(archive, pvault):
    (pvault / SRC).write_text("---\ntype: anatomy-sources\nclassifications: []\n---\n")
    code, out, _ = archive(*args(sub=None, classification=""))
    assert code == 0
    _assert_uncategorized(out, pvault)


@pytest.mark.parametrize("value", ['[""]', '["", "x"]'])
def test_empty_element_list_classifications_empty_classification_not_routed(archive, pvault, value):
    (pvault / SRC).write_text(f"---\ntype: anatomy-sources\nclassifications: {value}\n---\n")
    code, out, _ = archive(*args(sub=None, classification=""))
    assert code == 0
    _assert_uncategorized(out, pvault)
