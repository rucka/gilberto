import pytest
from pdf_helpers import make_pdf

HBA1C_IT = [
    "Laboratorio: Centro Analisi",
    "Data prelievo: 12/03/2026",
    "Referto di laboratorio",
    "Glicemia a digiuno 128 mg/dL valori di riferimento 70-100",
    "Emoglobina glicata HbA1c 7.1 %",
    "Campione: siero",
]
HBA1C_EN = [
    "Laboratory: Fictional Analysis Center",
    "Collected: 2026-03-12",
    "Laboratory report",
    "Fasting glucose 128 mg/dL reference range 70-100",
    "Hemoglobin A1c 7.1 %",
    "Specimen: serum",
]
LEUK_IT = [
    "Laboratorio: Centro Analisi",
    "Data prelievo: 12/03/2026",
    "Referto di laboratorio",
    "Emoglobina 14.2 g/dL valori di riferimento 12-16",
    "Glicemia 92 mg/dL",
    "Leucociti 6.5 10^3/uL",
]
LEUK_EN = [
    "Laboratory: Fictional Analysis Center",
    "Collected: 2026-03-12",
    "Laboratory report",
    "Hemoglobin 14.2 g/dL reference range 12-16",
    "Glucose 92 mg/dL",
    "Leukocytes 6.5 10^3/uL",
]
CASES = {
    "hba1c-microalbuminuria-it": HBA1C_IT + ["Microalbuminuria (urine): 25 mg/L", "Esito: da rivalutare"],
    "hba1c-microalbuminuria-en": HBA1C_EN + ["Urine albumin (urine): 25 mg/L", "Result: to be re-evaluated"],
    "shared-analytes-urine-line-it": LEUK_IT + ["Esame urine: nella norma", "Esito: nella norma per il paziente"],
    "shared-analytes-urine-line-en": LEUK_EN + ["Urine: normal", "Result: within normal limits for the patient"],
}
NO_URINE = {"hba1c-it": HBA1C_IT, "hba1c-en": HBA1C_EN, "shared-it": LEUK_IT, "shared-en": LEUK_EN}
SPECIMEN_ONLY = {
    "specimen-only-urinalysis-it": [
        "Laboratorio: Centro Analisi",
        "Data prelievo: 12/03/2026",
        "Referto di laboratorio",
        "Campione: urine del mattino",
        "Glucosio: assente",
        "Emoglobina: assente",
        "Leucociti: assenti",
        "Esito: nella norma",
    ],
    "specimen-only-urinalysis-en": [
        "Laboratory: Fictional Analysis Center",
        "Collected: 2026-03-12",
        "Laboratory report",
        "Specimen: morning urine",
        "Glucose: negative",
        "Hemoglobin: negative",
        "Leukocytes: negative",
        "Result: within normal limits",
    ],
}


@pytest.mark.parametrize("kind", list(CASES))
def test_shared_analyte_blood_panel_with_urine_line_not_lab_report(tmp_path, classify, kind):  # r3-8 AC1
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(CASES[kind]))
    out = classify(p)
    assert out["type"] != "lab-report"
    assert out["type"] == "blood-work" or p.with_name(p.name + ".classification.json").exists()


@pytest.mark.parametrize("kind", list(NO_URINE))
def test_shared_analyte_blood_panel_without_urine_not_lab_report(tmp_path, classify, kind):  # r3-8 AC1 control
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(NO_URINE[kind]))
    out = classify(p)
    assert out["type"] != "lab-report"
    assert out["type"] == "blood-work" or p.with_name(p.name + ".classification.json").exists()


@pytest.mark.parametrize("kind", list(SPECIMEN_ONLY))
def test_specimen_only_urinalysis_is_lab_report(tmp_path, classify, kind):  # r3-8 AC1 control
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(SPECIMEN_ONLY[kind]))
    out = classify(p)
    assert out["type"] == "lab-report"
    assert out["confidence"] >= 0.6
    assert not p.with_name(p.name + ".classification.json").exists()
