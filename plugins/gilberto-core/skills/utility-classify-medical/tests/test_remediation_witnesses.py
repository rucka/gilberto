import json

import pytest

DOB = "1980-01-01"


def sidecar(p):
    return p.with_name(p.name + ".classification.json")


@pytest.mark.parametrize("kind", ["realistic-blood-it", "realistic-blood-en"])
def test_blood_test_not_lab_report(pdf, classify, kind):  # r0-1 AC1
    p = pdf("b.pdf", kind)
    out = classify(p)
    assert out["type"] != "lab-report"
    assert out["type"] == "blood-work" or sidecar(p).exists()


@pytest.mark.parametrize("kind", ["dob-it-nato", "dob-it-nato-luogo", "dob-it-nata", "dob-it-nascita", "dob-en-birth", "dob-en-born"])
def test_dob_never_exam_date(pdf, run, kind):  # r0-2 AC1
    code, out, err = run("classify", str(pdf("d.pdf", kind)))
    assert code == 0, err
    assert json.loads(out)["exam_date"] is None
    assert DOB not in out


@pytest.mark.parametrize("kind", ["dob-sidecar-it", "dob-sidecar-luogo"])
def test_dob_never_in_sidecar(pdf, run, kind):  # r0-2 sidecar consumer
    p = pdf("d.pdf", kind)
    code, out, err = run("classify", str(p))
    assert code == 0, err
    assert json.loads(out)["type"] == "other"
    assert sidecar(p).exists()
    side = json.loads(sidecar(p).read_text())
    assert side["exam_date"] is None
    assert DOB not in sidecar(p).read_text()


@pytest.mark.parametrize("kind", ["tabular-it", "tabular-en"])
def test_tabular_sheet_not_non_it_en(pdf, classify, kind):  # r0-3 edge-case rule
    assert classify(pdf("t.pdf", kind))["classification_notes"] != "non-it-en"


def test_tabular_dob_not_exam_date(pdf, classify):  # r0-2 x r0-3 interaction
    assert classify(pdf("t.pdf", "tabular-it"))["exam_date"] != DOB
