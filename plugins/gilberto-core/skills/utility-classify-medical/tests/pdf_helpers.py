import io
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "script.py"

DOCS = {
    "blood-work": [
        "Laboratorio: Centro Analisi Fittizio",
        "Data prelievo: 12/03/2026",
        "Referto esami del sangue - Paziente: Mario Finto",
        "Emocromo completo",
        "Emoglobina 14.2 g/dL",
        "Glicemia 92 mg/dL",
        "Colesterolo totale 180 mg/dL",
        "Leucociti 6.1 x10^3/uL",
    ],
    "imaging": [
        "Struttura: Radiologia Fittizia",
        "Data esame: 2026-02-10",
        "Referto radiologico - Risonanza magnetica ginocchio",
        "Tecnica: sequenze T1 e T2, mezzo di contrasto non utilizzato",
        "Conclusioni: nessuna lesione. Radiografia di controllo non necessaria.",
        "Ecografia addominale non eseguita",
    ],
    "prescription": [
        "Ambulatorio: Dott. Rossi Finto",
        "Data: 05/01/2026",
        "Si prescrive al paziente la terapia con il farmaco indicato.",
        "Ricetta medica - prescrizione farmaci",
        "Posologia: 1 compressa due volte al giorno",
        "Principio attivo: ibuprofene 400 mg",
        "Confezione: 30 compresse. Non sostituibile.",
    ],
    "lab-report": [
        "Laboratory: Fictional Pathology Lab",
        "Date of report: 2026-04-20",
        "Laboratory report - analysis of specimen",
        "Specimen received for analysis, reference range applied",
        "Result: negative. Method: culture. Pathology notes follow.",
        "The sample was processed with the standard protocol.",
    ],
    "blood-work-en": [
        "Laboratory: Fictional Blood Lab",
        "Collected: 2026-05-02",
        "Blood test results for the patient",
        "Complete blood count (CBC)",
        "Hemoglobin 14.0 g/dL",
        "Cholesterol 170 mg/dL, glucose 90 mg/dL, hematocrit 42 %",
    ],
    "realistic-blood-it": [
        "Laboratorio: Centro Analisi",
        "Data prelievo: 12/03/2026",
        "Referto di laboratorio",
        "Esame: Emocromo",
        "Emoglobina 14.2 g/dL valori di riferimento 12-16",
        "Glicemia 92 mg/dL metodo enzimatico",
        "Colesterolo 180 mg/dL",
        "Campione: siero",
        "Esito: nella norma per il paziente",
    ],
    "realistic-blood-en": [
        "Laboratory: Fictional Analysis Center",
        "Collected: 2026-03-12",
        "Laboratory report",
        "Test: Complete blood count",
        "Hemoglobin 14.2 g/dL reference range 12-16",
        "Glucose 92 mg/dL method enzymatic",
        "Cholesterol 180 mg/dL",
        "Specimen: serum",
        "Result: within normal limits for the patient",
    ],
    "pathology-it": [
        "Laboratorio: Anatomia Fittizia",
        "Data referto: 14/04/2026",
        "Referto di laboratorio del paziente",
        "Esame colturale e istologico con coltura su campione",
        "Metodo: protocollo standard. Esito: negativo.",
        "Anatomia patologica: nessuna alterazione.",
    ],
    "dob-it-nato": [
        "Paziente nato il 01/01/1980",
        "Emocromo, emoglobina, glicemia, colesterolo del paziente per il controllo con la visita",
    ],
    "dob-it-nato-luogo": [
        "Paziente nato a Roma il 01/01/1980",
        "Emocromo, emoglobina, glicemia, colesterolo del paziente per il controllo con la visita",
    ],
    "dob-sidecar-it": [
        "Paziente nato il 01/01/1980",
        "Emoglobina per il controllo del paziente con la visita",
    ],
    "dob-sidecar-luogo": [
        "Paziente nato a Roma il 01/01/1980",
        "Emoglobina per il controllo del paziente con la visita",
    ],
    "dob-it-nata": [
        "Paziente nata il 01/01/1980",
        "Emocromo, emoglobina, glicemia, colesterolo del paziente per il controllo con la visita",
    ],
    "dob-it-nascita": [
        "Paziente: Mario Finto",
        "Data di nascita: 01/01/1980",
        "Emocromo, emoglobina, glicemia, colesterolo del paziente per il controllo con la visita",
    ],
    "dob-en-birth": [
        "Patient: John Doe",
        "Date of birth: 1980-01-01",
        "Blood test with hemoglobin, glucose, cholesterol and hematocrit for the patient",
    ],
    "dob-en-born": [
        "The patient was born 01/01/1980",
        "Blood test with hemoglobin, glucose, cholesterol and hematocrit for the patient",
    ],
    "dob-then-labelled": [
        "Paziente nato il 01/01/1980",
        "Data prelievo: 12/03/2026",
        "Emocromo, emoglobina, glicemia, colesterolo del paziente per il controllo con la visita",
    ],
    "tabular-it": [
        "Paziente: Mario Finto",
        "Data di nascita: 01/01/1980",
        "Data accettazione: 12/03/2026",
        "Emocromo",
        "Emoglobina 14",
        "Glicemia 92",
        "Colesterolo 180",
    ],
    "tabular-en": [
        "Patient: John Doe",
        "Date of birth: 1980-01-01",
        "Hemoglobin 14",
        "Glucose 92",
        "Cholesterol 180",
        "Hematocrit 42",
    ],
    "german-one-analyte": [
        "Das Dokument enthaelt Angaben zu der Untersuchung des Patienten.",
        "Die Ergebnisse sind in dem Bericht aufgefuehrt. Glucose 90.",
    ],
    "bad-date": [
        "Data prelievo: 31/02/2026",
        "Emocromo completo del paziente con emoglobina, glicemia e colesterolo",
    ],
    "no-match": [
        "Il paziente e in buona salute con un controllo di routine al giorno.",
    ],
    "low": [
        "Documento sanitario generico della struttura.",
        "Emoglobina nei limiti per il paziente.",
        "Il referto sara consegnato e la visita e stata effettuata.",
    ],
    "tie": [
        "Il paziente ha ricevuto il referto della visita.",
        "Emoglobina 14 g/dL, glicemia 90, colesterolo 180",
        "Risonanza magnetica, radiografia, ecografia",
    ],
    "non-it-en": [
        "Das Dokument enthaelt Angaben zu der Untersuchung des Patienten.",
        "Die Ergebnisse sind in dem Bericht und der Tabelle aufgefuehrt.",
        "Blut Haemoglobin Cholesterin Glukose Leukozyten und der Befund.",
    ],
}


def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(lines):
    stream = "BT /F1 11 Tf 14 TL 40 780 Td " + " ".join(f"({_esc(l)}) Tj T*" for l in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


def blank_pdf():
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(595, 842)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def encrypted_pdf():
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf(DOCS["blood-work"]))))
    w.encrypt("secret", algorithm="RC4-128")
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()
