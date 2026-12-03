import json

import pytest
from pdf_helpers import make_pdf

URINE = {
    "urinalysis-it": [
        "Laboratorio: Centro Analisi",
        "Data prelievo: 12/03/2026",
        "Referto di laboratorio",
        "Esame urine completo",
        "Campione: urine del mattino",
        "Peso specifico 1020 valori di riferimento 1010-1030",
        "pH 6 metodo strisce reattive",
        "Esito: nella norma per il paziente",
    ],
    "urinalysis-en": [
        "Laboratory: Fictional Testing Center",
        "Collected: 2026-03-12",
        "Laboratory report",
        "Urinalysis complete",
        "Specimen: morning urine",
        "Specific gravity 1.020 reference range 1.010-1.030",
        "pH 6 method reagent strips",
        "Result: within normal limits for the patient",
    ],
}
SUFFIX = {
    "esaminato": ["Campione esaminato il 12/03/2026", "Emocromo, emoglobina, glicemia, colesterolo del paziente"],
    "donato": ["Sangue donato il 12/03/2026", "Emocromo, emoglobina, glicemia, colesterolo del paziente"],
    "renato": ["Medico Renato Verdi 12/03/2026", "Emocromo, emoglobina, glicemia, colesterolo del paziente"],
    "assegnata": ["Pratica assegnata 12/03/2026", "Emocromo, emoglobina, glicemia, colesterolo del paziente"],
}


def _pdf(tmp_path, lines):
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf(lines))
    return p


@pytest.mark.parametrize("kind", list(URINE))
def test_urinalysis_is_lab_report(tmp_path, run, kind):  # r1-6 AC2
    p = _pdf(tmp_path, URINE[kind])
    code, out, err = run("classify", str(p))
    assert code == 0, err
    res = json.loads(out)
    assert res["type"] == "lab-report"
    assert res["confidence"] >= 0.6
    assert not p.with_name(p.name + ".classification.json").exists()


@pytest.mark.parametrize("kind", list(SUFFIX))
def test_nato_suffix_word_keeps_exam_date(tmp_path, classify, kind):  # r1-7 AC1
    assert classify(_pdf(tmp_path, SUFFIX[kind]))["exam_date"] == "2026-03-12"
