from projects_archive_helpers import args

SRC = "anatomy/playbooks/projects/sources/venture.md"


def _cfg(pvault, value):
    (pvault / SRC).write_text(f"---\ntype: anatomy-sources\nclassifications: {value}\n---\n")


def test_scalar_classifications_exact_routes(archive, pvault):
    _cfg(pvault, "brand-deal")
    code, out, _ = archive(*args(sub=None, classification="brand-deal"))
    assert code == 0 and "projects/venture/e1.md" in out["written"]


def test_list_classifications_exact_routes(archive, pvault):
    _cfg(pvault, '["brand-deal"]')
    code, out, _ = archive(*args(sub=None, classification="brand-deal"))
    assert code == 0 and "projects/venture/e1.md" in out["written"]


def test_list_classifications_prefix_not_routed(archive, pvault):
    _cfg(pvault, '["brand-deal"]')
    code, out, _ = archive(*args(sub=None, classification="card"))
    assert code == 0 and "projects/_uncategorized/e1.md" in out["written"]
    assert not (pvault / "projects/venture/e1.md").exists()


def test_sub_named_like_classification_routes(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="editorial"))
    assert code == 0 and "projects/editorial/e1.md" in out["written"]
