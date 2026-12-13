import json
import os

import pytest
from pdf_helpers import make_pdf

HEAD_IT = ["Laboratorio: Centro Analisi", "Data prelievo: 12/03/2026", "Referto di laboratorio"]
HEAD_EN = ["Laboratory: Fictional Analysis Center", "Collected: 2026-03-12", "Laboratory report"]
ANALYTES_IT = ["Glucosio: assente", "Emoglobina: assente", "Leucociti: assenti", "Esito: nella norma"]
ANALYTES_EN = ["Glucose: negative", "Hemoglobin: negative", "Leukocytes: negative", "Result: within normal limits"]
DIPSTICK_IT = ["Peso specifico 1015", "Nitriti: negativi", "Corpi chetonici: assenti"]
DIPSTICK_EN = ["Specific gravity 1015", "Nitrites: negative", "Ketones: negative"]
BLOOD_IT = ["Esame: Emocromo", "Emoglobina 14.2 g/dL valori di riferimento 12-16", "Glicemia 92 mg/dL", "Colesterolo 180 mg/dL", "Campione: siero"]

SUBJECT = {
    "heading-esame-urine-it": HEAD_IT + ["Esame delle urine"] + ANALYTES_IT,
    "heading-esame-urine-completo-it": HEAD_IT + ["Esame: urine completo"] + ANALYTES_IT,
    "heading-analisi-urine-it": HEAD_IT + ["Analisi delle urine"] + ANALYTES_IT,
    "heading-urinalysis-en": HEAD_EN + ["Urinalysis"] + ANALYTES_EN,
    "heading-test-urinalysis-en": HEAD_EN + ["Test: Urinalysis"] + ANALYTES_EN,
    "heading-urine-analysis-en": HEAD_EN + ["Urine analysis"] + ANALYTES_EN,
    "dipstick-only-it": HEAD_IT + DIPSTICK_IT + ANALYTES_IT,
    "dipstick-only-en": HEAD_EN + DIPSTICK_EN + ANALYTES_EN,
    "sample-synonym-it": HEAD_IT + ["Tipo campione: urine del mattino"] + ANALYTES_IT,
    "sample-synonym-en": HEAD_EN + ["Sample: morning urine"] + ANALYTES_EN,
}
COMBINED = {
    "blood-plus-urine-heading-it": HEAD_IT + BLOOD_IT + ["Esame delle urine", "Colore: giallo"],
    "blood-plus-two-dipsticks-it": HEAD_IT + BLOOD_IT + ["Chetoni: assenti", "Nitriti: negativi"],
    "blood-plus-urinalysis-heading-en": HEAD_EN + ["Test: CBC", "Hemoglobin 14.2 g/dL reference range 12-16", "Cholesterol 180 mg/dL", "Specimen: serum", "Urinalysis", "Color: yellow"],
    "blood-plus-two-dipsticks-en": HEAD_EN + ["Test: CBC", "Hemoglobin 14.2 g/dL reference range 12-16", "Cholesterol 180 mg/dL", "Specimen: serum", "Ketones: negative", "Nitrites: negative"],
}
INCIDENTAL = {
    "blood-urine-result-line-it": HEAD_IT + BLOOD_IT + ["Esame urine: nella norma", "Esito: nella norma"],
    "blood-urinalysis-result-line-en": HEAD_EN + ["Test: CBC", "Hemoglobin 14.2 g/dL reference range 12-16", "Glucose 92 mg/dL", "Cholesterol 180 mg/dL", "Specimen: serum", "Urinalysis: normal", "Result: within normal limits"],
    "blood-single-nitrite-it": HEAD_IT + BLOOD_IT + ["Nitriti: negativi", "Esito: nella norma"],
}


def _go(tmp_path, lines):
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(lines))
    return p


def _side(p):
    return p.with_name(p.name + ".classification.json")


@pytest.mark.parametrize("kind", list(SUBJECT))
def test_urine_subject_without_specimen_line_is_lab_report(tmp_path, classify, kind):  # AC1 r5-9
    p = _go(tmp_path, SUBJECT[kind])
    out = classify(p)
    assert out["type"] == "lab-report"
    assert out["confidence"] >= 0.6
    assert not _side(p).exists()


@pytest.mark.parametrize("kind", list(COMBINED))
def test_blood_panel_with_urine_heading_or_dipsticks_stays_blood_work(tmp_path, classify, kind):  # r0-1 blood evidence dominates
    out = classify(_go(tmp_path, COMBINED[kind]))
    assert out["type"] == "blood-work"


@pytest.mark.parametrize("kind", list(INCIDENTAL))
def test_incidental_urine_mention_stays_not_lab_report(tmp_path, classify, kind):  # AC1 control
    p = _go(tmp_path, INCIDENTAL[kind])
    out = classify(p)
    assert out["type"] != "lab-report"


def test_stale_sidecar_removed_when_threshold_lets_classification_through(tmp_path, run):  # AC2 r0-4
    p = _go(tmp_path, HEAD_IT + BLOOD_IT)
    code, out, _ = run("classify", str(p), "--threshold", "1")
    assert code == 0 and json.loads(out)["type"] == "other"
    assert _side(p).exists()
    code, out, _ = run("classify", str(p))
    assert code == 0 and json.loads(out)["type"] == "blood-work"
    assert not _side(p).exists()


def test_no_sidecar_is_not_created_when_confident(tmp_path, run):  # AC2 control
    p = _go(tmp_path, HEAD_IT + BLOOD_IT)
    code, out, _ = run("classify", str(p))
    assert code == 0 and not _side(p).exists()


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs enforced dir permissions")
def test_unwritable_dir_is_structured_error_not_traceback(tmp_path, run):  # AC3 r0-5
    d = tmp_path / "ro"
    d.mkdir()
    p = _go(d, HEAD_IT + BLOOD_IT)
    d.chmod(0o555)
    try:
        code, out, err = run("classify", str(p), "--threshold", "1")
    finally:
        d.chmod(0o755)
    assert code == 1 and out == ""
    assert json.loads(err.strip().splitlines()[-1])["errors"][0]["code"] == "sidecar-unwritable"
    assert not _side(p).exists()
