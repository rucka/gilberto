import json

import pytest
from pulse_archive_helpers import args


def test_ac4_unknown_sub_non_interactive_uncategorized(archive, pvault):
    code, out, err = archive(*args(sub="newsub"))
    assert code == 0 and "pulse/_uncategorized/e1.md" in out["written"]
    assert not (pvault / "pulse/newsub").exists() and "_uncategorized" in err
    assert "sub: []" in (pvault / "pulse/_uncategorized/e1.md").read_text()


def test_ac4_unknown_sub_confirmed(archive, pvault):
    code, out, _ = archive(*args(sub="newsub"), "--confirm-sub")
    assert code == 0 and 'sub: ["newsub"]' in (pvault / "pulse/newsub/e1.md").read_text()


def test_confirm_sub_noop_on_known(archive, pvault):
    archive(*args(), "--confirm-sub")
    assert (pvault / "pulse/wearable/e1.md").is_file()


def test_ac4_low_confidence_not_routed(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="medical", confidence="0.4"))
    assert code == 0 and "pulse/_uncategorized/e1.md" in out["written"]
    assert not (pvault / "pulse/medical").exists()


def test_confidence_at_threshold_routes(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="medical", confidence="0.7"))
    assert "pulse/medical/e1.md" in out["written"]


def test_custom_threshold(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="medical", confidence="0.8", threshold="0.9"))
    assert "pulse/_uncategorized/e1.md" in out["written"]


def test_unknown_classification_not_routed(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="sleep"))
    assert "pulse/_uncategorized/e1.md" in out["written"]


def test_no_sub_no_classification_not_routed(archive, pvault):
    code, out, _ = archive(*args(sub=None))
    assert code == 0 and "pulse/_uncategorized/e1.md" in out["written"]


@pytest.mark.parametrize("bad", ["x", "1.5", "-0.1", "nan"])
def test_invalid_confidence(archive, pvault, snap, bad):
    before = snap(pvault)
    code, out, _ = archive(*args(sub=None, classification="medical", confidence=bad))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS" and snap(pvault) == before


def test_interactive_unknown_sub_writes_proposal_only(archive, pvault, snap):
    before = snap(pvault)
    code, out, _ = archive(*args(sub="newsub"), "--interactive")
    assert code == 0 and out["status"] == "proposal" and out["written"] == ["pulse/.e1.proposal.json"]
    assert json.loads((pvault / "pulse/.e1.proposal.json").read_text()) == {
        "entity": "e1",
        "sub": "newsub",
        "classification": None,
        "confidence": None,
        "reason": "unknown-sub",
    }
    assert set(snap(pvault)) - set(before) == {"pulse/.e1.proposal.json"}


def test_interactive_low_confidence_proposal(archive, pvault):
    code, out, _ = archive(*args(sub=None, classification="medical", confidence="0.2"), "--interactive")
    p = json.loads((pvault / "pulse/.e1.proposal.json").read_text())
    assert out["status"] == "proposal" and p["reason"] == "low-confidence" and p["classification"] == "medical" and p["confidence"] == 0.2
    assert not (pvault / "pulse/medical").exists()


def test_interactive_known_sub_writes_note(archive, pvault):
    code, out, _ = archive(*args(), "--interactive")
    assert out["status"] == "ok" and "pulse/wearable/e1.md" in out["written"]
    assert not (pvault / "pulse/.e1.proposal.json").exists()


def _scalar_config(pvault):
    (pvault / "anatomy/playbooks/pulse/sources/wearable.md").write_text("---\ntype: anatomy-sources\nclassifications: cardiology-device\n---\n")


def _assert_uncategorized(out, pvault):
    assert "pulse/_uncategorized/e1.md" in out["written"]
    assert "pulse/wearable/e1.md" not in out["written"]
    assert not (pvault / "pulse/wearable/e1.md").exists()
    assert "sub: []" in (pvault / "pulse/_uncategorized/e1.md").read_text()


def test_scalar_classifications_prefix_not_routed(archive, pvault):
    _scalar_config(pvault)
    code, out, _ = archive(*args(sub=None, classification="card"))
    assert code == 0
    _assert_uncategorized(out, pvault)


def test_scalar_classifications_empty_not_routed(archive, pvault):
    _scalar_config(pvault)
    code, out, _ = archive(*args(sub=None, classification=""))
    assert code == 0
    _assert_uncategorized(out, pvault)


@pytest.mark.parametrize("value", ["123", "true", "1.5"])
def test_nonstring_scalar_classifications_not_routed(archive, pvault, value):
    (pvault / "anatomy/playbooks/pulse/sources/wearable.md").write_text(f"---\ntype: anatomy-sources\nclassifications: {value}\n---\n")
    code, out, _ = archive(*args(sub=None, classification="cardiology-device"))
    assert code == 0
    _assert_uncategorized(out, pvault)


def test_json_object_classifications_not_routed(archive, pvault):
    (pvault / "anatomy/playbooks/pulse/sources/wearable.md").write_text('---\ntype: anatomy-sources\nclassifications: {"cardiology-device": 1}\n---\n')
    code, out, _ = archive(*args(sub=None, classification="cardiology-device"))
    assert code == 0
    _assert_uncategorized(out, pvault)
