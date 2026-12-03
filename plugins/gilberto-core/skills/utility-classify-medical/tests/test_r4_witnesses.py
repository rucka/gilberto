import pytest
from pdf_helpers import make_pdf

IT = [
    "Laboratorio: Centro Analisi",
    "Data prelievo: 12/03/2026",
    "Referto di laboratorio",
    "Esame: Emocromo",
    "Emoglobina 14.2 g/dL valori di riferimento 12-16",
    "Glicemia 92 mg/dL metodo enzimatico",
    "Colesterolo 180 mg/dL",
    "Campione: siero",
]
EN = [
    "Laboratory: Fictional Analysis Center",
    "Collected: 2026-03-12",
    "Laboratory report",
    "Test: Complete blood count (CBC)",
    "Hemoglobin 14.2 g/dL reference range 12-16",
    "Glucose 92 mg/dL method enzymatic",
    "Cholesterol 180 mg/dL",
    "Specimen: serum",
]
CASES = {
    "blood-plus-urine-line-it": IT + ["Esame urine: nella norma", "Esito: nella norma per il paziente"],
    "blood-plus-urine-line-en": EN + ["Urine: normal", "Result: within normal limits for the patient"],
    "blood-plus-urina-singular-it": IT + ["Esame urina: nella norma", "Esito: nella norma per il paziente"],
    "blood-plus-urinalysis-line-en": EN + ["Urinalysis: normal", "Result: within normal limits for the patient"],
    "blood-plus-multi-urine-lines-it": IT + ["Esame urine: nella norma", "Urine: glucosio assente, proteine assenti", "Esito: nella norma per il paziente"],
    "blood-plus-multi-urine-lines-en": EN + ["Urine: normal", "Urine glucose: negative, protein: negative", "Result: within normal limits for the patient"],
    "blood-plus-vie-urinarie-it": IT + ["Nota: nessuna patologia delle vie urinarie", "Esito: nella norma per il paziente"],
    "blood-plus-urinary-note-en": EN + ["Note: no urinary tract complaints", "Result: within normal limits for the patient"],
}


@pytest.mark.parametrize("kind", list(CASES))
def test_blood_panel_with_incidental_urine_not_lab_report(tmp_path, classify, kind):  # r3-8 AC1 (r0-1 root cause)
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(CASES[kind]))
    out = classify(p)
    assert out["type"] != "lab-report"
    assert out["type"] == "blood-work" or p.with_name(p.name + ".classification.json").exists()
