import json

import pytest
from pdf_helpers import make_pdf

URINE = {
    "urinalysis-analytes-it": [
        "Laboratorio: Centro Analisi",
        "Data prelievo: 12/03/2026",
        "Referto di laboratorio",
        "Esame urine completo",
        "Campione: urine del mattino",
        "Peso specifico 1020 valori di riferimento 1010-1030",
        "pH 6 metodo strisce reattive",
        "Glucosio: assente",
        "Emoglobina: assente",
        "Leucociti: assenti",
        "Esito: nella norma per il paziente",
    ],
    "urinalysis-analytes-en": [
        "Laboratory: Fictional Testing Center",
        "Collected: 2026-03-12",
        "Laboratory report",
        "Urinalysis complete",
        "Specimen: morning urine",
        "Specific gravity 1.020 reference range 1.010-1.030",
        "pH 6 method reagent strips",
        "Glucose: negative",
        "Hemoglobin: negative",
        "Leukocytes: negative",
        "Result: within normal limits for the patient",
    ],
}


@pytest.mark.parametrize("kind", list(URINE))
def test_urinalysis_with_dipstick_analytes_is_lab_report(tmp_path, run, kind):  # r1-6 AC2
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(URINE[kind]))
    code, out, err = run("classify", str(p))
    assert code == 0, err
    res = json.loads(out)
    assert res["type"] == "lab-report"
    assert res["confidence"] >= 0.6
    assert not p.with_name(p.name + ".classification.json").exists()
