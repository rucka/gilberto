---
name: utility-classify-medical
description: Classify a medical PDF (text layer) as blood-work, imaging, prescription, lab-report or other with deterministic keyword heuristics; prints JSON with type, confidence, exam_date, lab_name. Low confidence, ties, no-text and non-IT/EN → `other` plus a `<pdf>.classification.json` sidecar proposal. Never moves the PDF, no LLM, no network.
---

# utility-classify-medical

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" classify <pdf> [--threshold=0.6]
```

- Requires `pypdf` (`pip install -r plugins/gilberto-core/requirements.txt`); missing → `pypdf-missing`.
- stdout JSON (sorted keys): `{type, confidence, exam_date, lab_name, classification_notes}`.
  - `type`: `blood-work | imaging | prescription | lab-report | other`.
  - `confidence`: float in [0,1] (`hits/(hits+2)`, hits = distinct keyword rules matched for the winning type).
  - `exam_date`: ISO `YYYY-MM-DD` or `null` (keyword-labelled date first; `dd/mm/yyyy` is day-first).
  - `lab_name`: value of a `Laboratorio|Laboratory|Lab|Struttura|Clinica|Ospedale|…:` line, or `null`.
  - `classification_notes`: code only — `matched:<n>`, `low-confidence:<type>`, `tie:<a>,<b>`, `no-text`, `non-it-en`, `no-match`. Never raw document text.
- Confidence < `--threshold` (default 0.6, range [0,1]) → `type: other` + sidecar `<pdf>.classification.json` (same fields + `candidates: [{type, confidence}]`). Tie of top types → `other` + sidecar. Scanned PDF (no text layer) → `other`, confidence 0, `no-text`, sidecar; no OCR. Non-Italian/English text → `other`, `non-it-en`.
- Urine as the document subject (specimen/sample line, a heading such as `Esame delle urine`/`Urinalysis`, or ≥2 dipstick analytes) boosts `lab-report`, unless a blood-only signal (emocromo, colesterolo, ematocrito, trigliceridi, CBC/piastrine, "esami del sangue") is present — a heading or dipsticks inside a blood panel do not; an incidental urine mention in a blood panel does not either.
- Idempotent: output is byte-identical on re-run; the sidecar is rewritten only when its content changes and removed when a later run classifies confidently (stale proposal).
- Errors (exit 1, stdout empty, JSON `{"errors":[{code}]}` on stderr, no sidecar): `pdf-missing`, `pdf-corrupt`, `pdf-encrypted`, `pypdf-missing`, `INVALID_ARGS`, `sidecar-unwritable` (sidecar cannot be written/removed, e.g. read-only dir).
- Writes only the sidecar next to the PDF; never moves or deletes the PDF (routing belongs to the archive story).
