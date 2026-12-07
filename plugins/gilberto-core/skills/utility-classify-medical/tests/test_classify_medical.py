import json

import pytest

KEYS = {"type", "confidence", "exam_date", "lab_name", "classification_notes"}


def sidecar(p):
    return p.with_name(p.name + ".classification.json")


def test_blood_work_json(pdf, classify):  # AC1
    p = pdf("b.pdf", "blood-work")
    out = classify(p)
    assert set(out) == KEYS and out["type"] == "blood-work"
    assert 0 <= out["confidence"] <= 1 and out["confidence"] >= 0.6
    assert out["exam_date"] == "2026-03-12" and out["lab_name"] == "Centro Analisi Fittizio"
    assert isinstance(out["classification_notes"], str)
    assert not sidecar(p).exists()


def test_blood_work_english(pdf, classify):  # AC1
    out = classify(pdf("b.pdf", "blood-work-en"))
    assert out["type"] == "blood-work" and out["exam_date"] == "2026-05-02" and out["lab_name"] == "Fictional Blood Lab"


@pytest.mark.parametrize("kind", ["imaging", "prescription", "lab-report"])
def test_other_types(pdf, classify, kind):  # AC2
    out = classify(pdf("d.pdf", kind))
    assert out["type"] == kind and out["confidence"] >= 0.6


def test_iso_and_slash_dates(pdf, classify):  # AC2
    assert classify(pdf("i.pdf", "imaging"))["exam_date"] == "2026-02-10"
    assert classify(pdf("p.pdf", "prescription"))["exam_date"] == "2026-01-05"


def test_output_has_no_raw_text(pdf, run):  # business rule
    p = pdf("b.pdf", "blood-work")
    _, out, _ = run("classify", str(p))
    assert "Mario" not in out and "Emoglobina" not in out and "14.2" not in out


def test_low_confidence_other_and_sidecar(pdf, classify):  # AC3
    p = pdf("l.pdf", "low")
    out = classify(p)
    assert out["type"] == "other" and out["confidence"] < 0.6
    side = json.loads(sidecar(p).read_text())
    assert side["type"] == "other" and "candidates" in side
    assert p.exists()


def test_threshold_override(pdf, classify):  # AC3
    p = pdf("b.pdf", "blood-work")
    out = classify(p, "--threshold=1")
    assert out["type"] == "other" and sidecar(p).exists()
    cand = json.loads(sidecar(p).read_text())["candidates"]
    assert cand[0]["type"] == "blood-work"
    q = pdf("l.pdf", "low")
    out = classify(q, "--threshold=0")
    assert out["type"] != "other" and not sidecar(q).exists()


def test_invalid_threshold(pdf, run):  # AC3
    code, out, err = run("classify", str(pdf("b.pdf", "blood-work")), "--threshold=2")
    assert code == 1 and out == "" and json.loads(err)["errors"][0]["code"] == "INVALID_ARGS"


def test_idempotent(pdf, run, tmp_path):  # AC4
    p = pdf("l.pdf", "low")
    _, a, _ = run("classify", str(p))
    side1 = sidecar(p).read_bytes()
    before = sorted(x.name for x in tmp_path.iterdir())
    _, b, _ = run("classify", str(p))
    assert a == b and side1 == sidecar(p).read_bytes()
    assert sorted(x.name for x in tmp_path.iterdir()) == before


def test_idempotent_no_sidecar(pdf, run, tmp_path):  # AC4
    p = pdf("b.pdf", "blood-work")
    _, a, _ = run("classify", str(p))
    before = sorted(x.name for x in tmp_path.iterdir())
    _, b, _ = run("classify", str(p))
    assert a == b and sorted(x.name for x in tmp_path.iterdir()) == before


def test_sorted_keys(pdf, run):  # AC4
    _, out, _ = run("classify", str(pdf("b.pdf", "blood-work")))
    assert list(json.loads(out)) == sorted(KEYS)


def test_no_text(pdf, classify):  # edge
    p = pdf("s.pdf", "blank")
    out = classify(p)
    assert out["type"] == "other" and out["confidence"] == 0 and "no-text" in out["classification_notes"]
    assert sidecar(p).exists()


def test_tie(pdf, classify):  # edge
    p = pdf("t.pdf", "tie")
    out = classify(p)
    assert out["type"] == "other" and "tie" in out["classification_notes"]
    types = {c["type"] for c in json.loads(sidecar(p).read_text())["candidates"]}
    assert {"blood-work", "imaging"} <= types


def test_non_it_en(pdf, classify):  # edge
    p = pdf("n.pdf", "non-it-en")
    out = classify(p)
    assert out["type"] == "other" and "non-it-en" in out["classification_notes"]


@pytest.mark.parametrize("kind", ["corrupt", "encrypted"])
def test_unreadable_pdf_errors(pdf, run, kind):  # edge
    p = pdf("x.pdf", kind)
    code, out, err = run("classify", str(p))
    assert code == 1 and out == ""
    assert json.loads(err)["errors"][0]["code"] == {"corrupt": "pdf-corrupt", "encrypted": "pdf-encrypted"}[kind]
    assert not sidecar(p).exists()


def test_missing_pdf(run, tmp_path):  # edge
    code, out, err = run("classify", str(tmp_path / "nope.pdf"))
    assert code == 1 and out == "" and json.loads(err)["errors"][0]["code"] == "pdf-missing"
    assert not list(tmp_path.iterdir())


def test_bad_args(run):  # edge
    code, out, err = run("classify")
    assert code == 1 and json.loads(err)["errors"][0]["code"] == "INVALID_ARGS"


def test_pdf_never_moved(pdf, run):  # business rule
    p = pdf("b.pdf", "blood-work")
    data = p.read_bytes()
    run("classify", str(p))
    assert p.read_bytes() == data


def test_pypdf_missing(pdf, run, mod, monkeypatch):  # risk
    p = pdf("b.pdf", "blood-work")
    monkeypatch.setitem(__import__("sys").modules, "pypdf", None)
    code, out, err = run("classify", str(p))
    assert code == 1 and json.loads(err)["errors"][0]["code"] == "pypdf-missing"


def test_invalid_date_is_null(pdf, classify):  # edge
    assert classify(pdf("d.pdf", "bad-date"))["exam_date"] is None


def test_no_keyword_match(pdf, classify):  # edge
    p = pdf("m.pdf", "no-match")
    out = classify(p)
    assert out["type"] == "other" and out["confidence"] == 0 and "no-match" in out["classification_notes"]
    assert sidecar(p).exists()
