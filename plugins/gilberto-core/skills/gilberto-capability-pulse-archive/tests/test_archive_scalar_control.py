from pulse_archive_helpers import args

SRC = "anatomy/playbooks/pulse/sources/wearable.md"


def _cfg(pvault, value):
    (pvault / SRC).write_text(f"---\ntype: anatomy-sources\nclassifications: {value}\n---\n")


def test_scalar_classifications_exact_routes(archive, pvault):
    _cfg(pvault, "cardiology-device")
    code, out, _ = archive(*args(sub=None, classification="cardiology-device"))
    assert code == 0 and "pulse/wearable/e1.md" in out["written"]


def test_list_classifications_exact_routes(archive, pvault):
    _cfg(pvault, '["cardiology-device"]')
    code, out, _ = archive(*args(sub=None, classification="cardiology-device"))
    assert code == 0 and "pulse/wearable/e1.md" in out["written"]


def test_list_classifications_prefix_not_routed(archive, pvault):
    _cfg(pvault, '["cardiology-device"]')
    code, out, _ = archive(*args(sub=None, classification="card"))
    assert code == 0 and "pulse/_uncategorized/e1.md" in out["written"]
    assert not (pvault / "pulse/wearable/e1.md").exists()


def test_sub_named_like_classification_routes(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="medical"))
    assert code == 0 and "pulse/medical/e1.md" in out["written"]
