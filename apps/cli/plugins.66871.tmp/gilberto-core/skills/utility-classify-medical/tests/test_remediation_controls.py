import pytest


@pytest.mark.parametrize("kind", ["lab-report", "pathology-it"])
def test_pure_lab_report_stays_lab_report(pdf, classify, kind):  # r0-1 control
    assert classify(pdf("l.pdf", kind))["type"] == "lab-report"


def test_labelled_date_wins_over_dob(pdf, classify):  # r0-2 control
    assert classify(pdf("d.pdf", "dob-then-labelled"))["exam_date"] == "2026-03-12"


def test_german_with_one_analyte_stays_non_it_en(pdf, classify):  # r0-3 control
    out = classify(pdf("g.pdf", "german-one-analyte"))
    assert out["type"] == "other" and out["classification_notes"] == "non-it-en"
