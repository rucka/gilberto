import json
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib.atomic_write import atomic_write  # noqa: E402
from _lib.result import ArgParser, MechanicError, log  # noqa: E402

THRESHOLD = 0.6
TYPES = ("blood-work", "imaging", "prescription", "lab-report")
RULES = {
    "blood-work": [r"emocromo", r"emoglobina|hemoglobin", r"glicemia|glucos[eio]|glucose", r"colesterolo|cholesterol", r"leucociti|leukocytes|white blood", r"ematocrito|hematocrit", r"esami? del sangue|blood (test|work|count)", r"trigliceridi|triglycerides", r"\bcbc\b|piastrine|platelets"],
    "imaging": [r"radiolog", r"risonanza|\bmri\b", r"\btac\b|tomografia|\bct scan\b", r"ecografia|ultrasound|sonograph", r"radiografia|x-?ray", r"mezzo di contrasto|contrast", r"sequenze|\bt[12]\b", r"conclusioni|impression|findings", r"mammografia|mammograph"],
    "prescription": [r"ricetta|prescription", r"prescrizione|prescribed", r"posologia|dosage|posology", r"principio attivo|active ingredient", r"compresse|tablets?|capsule", r"confezione|\bpackage\b", r"farmac|medication|drug", r"sostituibile|substitut", r"\bmg\b.*(die|giorno|day)"],
    "lab-report": [r"laboratory report|referto di laboratorio|referto del laboratorio", r"pathology|patologia|anatomia patologica", r"\bculture\b|coltura|colturale", r"microbiolog|istolog|histolog", r"\burin[ae]\b|urinalysis|urinari", r"\bspecimen\b|campione", r"reference range|valori di riferimento", r"\bmethod\b|metodo", r"\banalysis\b|\bprotocol\b|protocollo", r"\bresult\b|\bresults\b|\besito\b"],
}
GENERIC_LAB = 5
BLOOD_ONLY = (0, 3, 5, 6, 7, 8)  # blood-work rules a urinalysis does not carry (emoglobina/glucosio/leucociti do appear in urine)
URINE = 4
SUBJECT_BONUS = 2
URINE_SPECIMEN = re.compile(r"(?:campione|specimen|sample|materiale)\s*:[^\n]*\burin", re.I)
URINE_HEADING = re.compile(r"^\s*(?:(?:esame|test|analisi|tipo esame)\s*:\s*)?(?:(?:esame|analisi)\s+(?:(?:completo|chimico[- ]fisico)\s+)?(?:delle?\s+)?urin[ae](?:\s+completo)?|urine(?:\s+(?:analysis|routine|completo))?|urinalysis)\s*$", re.I | re.M)
URINE_DIPSTICK = [re.compile(r) for r in (r"peso specifico|specific gravity", r"nitriti|nitrites?", r"chetoni|ketones?", r"urobilinogeno|urobilinogen")]
GENERIC_WEIGHT = 0.25
STOP = {
    "it": {"il", "lo", "la", "di", "che", "per", "con", "del", "della", "dei", "delle", "una", "nel", "non", "al", "un", "da", "e", "dal", "sono", "paziente", "referto", "esame"},
    "en": {"the", "of", "and", "for", "with", "was", "were", "is", "are", "patient", "report", "result", "results", "to", "in"},
}
DATE_KEY = r"(?:data|date)(?:\s+(?:del|di|of))?\s*(?:prelievo|esame|referto|exam|report|collection|test)?|collected|prelievo"
BIRTH_RE = re.compile(r"\bnat[oa]\b|nascita|birth|\bborn\b|\bdob\b", re.I)
DATE_RE = r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})"
LAB_RE = re.compile(r"^\s*(?:laboratorio|laboratory|lab|struttura|facility|ambulatorio|clinica|clinic|ospedale|hospital)\s*:\s*(.+?)\s*$", re.I | re.M)


def _read(path):
    if not os.path.isfile(path):
        raise MechanicError("pdf-missing")
    try:
        from pypdf import PdfReader
    except ImportError:
        raise MechanicError("pypdf-missing", hint="pip install -r plugins/gilberto-core/requirements.txt")
    try:
        r = PdfReader(path)
        if r.is_encrypted:
            raise MechanicError("pdf-encrypted")
        return "\n".join(p.extract_text() or "" for p in r.pages)
    except MechanicError:
        raise
    except Exception:
        raise MechanicError("pdf-corrupt")


def _iso(s):
    p = re.split(r"[/.\-]", s)
    y, mo, d = p if len(p[0]) == 4 else (p[2], p[1], p[0])
    try:
        return date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


def _exam_date(text):
    for i, rx in enumerate((rf"(?:{DATE_KEY})\s*[:\-]?\s*{DATE_RE}", DATE_RE)):
        for m in re.finditer(rx, text, re.I):
            if i and BIRTH_RE.search(text[text.rfind("\n", 0, m.start()) + 1 : m.start()]):
                continue
            d = _iso(m.group(1))
            if d:
                return d
    return None


def _lab_name(text):
    m = LAB_RE.search(text)
    return m.group(1)[:80] if m else None


def _hits(text):
    low = text.lower()
    return {t: [bool(re.search(rx, low)) for rx in RULES[t]] for t in TYPES}


def _language_ok(text, hits):
    words = set(re.findall(r"[a-zà-ú]+", text.lower()))
    return sum(len(words & s) for s in STOP.values()) + sum(sum(h) for h in hits.values()) >= 3


def _scores(hits, text):
    blood_only = any(hits["blood-work"][i] for i in BLOOD_ONLY)
    heading = URINE_HEADING.search(text) or sum(bool(r.search(text.lower())) for r in URINE_DIPSTICK) >= 2
    subject = bool(URINE_SPECIMEN.search(text) or (heading and not blood_only))
    w = 1 if subject or not any(hits["blood-work"]) else GENERIC_WEIGHT
    if not subject and any(hits["blood-work"]):
        hits = {**hits, "lab-report": [x and i != URINE for i, x in enumerate(hits["lab-report"])]}
    scores = {t: sum(w if t == "lab-report" and i >= GENERIC_LAB else 1 for i, x in enumerate(h) if x) for t, h in hits.items()}
    if subject:
        scores["lab-report"] += SUBJECT_BONUS
    return scores


def _conf(hits):
    return round(hits / (hits + 2), 2)


def classify(text, threshold):
    meta = {"exam_date": _exam_date(text), "lab_name": _lab_name(text)}
    cand = []

    def result(t, conf, notes):
        return {"type": t, "confidence": conf, "classification_notes": notes, **meta}, cand

    if not text.strip():
        return result("other", 0, "no-text")
    hits = _hits(text)
    scores = _scores(hits, text)
    cand = [{"type": t, "confidence": _conf(h)} for t, h in sorted(scores.items(), key=lambda x: (-x[1], x[0])) if h]
    if not _language_ok(text, hits):
        return result("other", 0, "non-it-en")
    best = max(scores.values())
    top = sorted(t for t, h in scores.items() if h == best)
    if best == 0:
        return result("other", 0, "no-match")
    if len(top) > 1:
        return result("other", _conf(best), "tie:" + ",".join(top))
    conf = _conf(best)
    if conf < threshold:
        return result("other", conf, f"low-confidence:{top[0]}")
    return result(top[0], conf, f"matched:{best:g}")


def _run(argv):
    p = ArgParser(prog="utility-classify-medical")
    p.add_argument("command", choices=["classify"])
    p.add_argument("pdf")
    p.add_argument("--threshold", type=float, default=THRESHOLD)
    a = p.parse_args(argv)
    if not 0 <= a.threshold <= 1:
        raise MechanicError("INVALID_ARGS", detail="threshold must be in [0,1]")
    out, cand = classify(_read(a.pdf), a.threshold)
    if out["type"] == "other":
        side = a.pdf + ".classification.json"
        body = json.dumps({**out, "candidates": cand}, sort_keys=True, indent=2) + "\n"
        try:
            if not (os.path.isfile(side) and open(side, encoding="utf-8").read() == body):
                atomic_write(side, body)
        except OSError as e:
            raise MechanicError("sidecar-unwritable", detail=e.strerror or type(e).__name__)
    elif os.path.isfile(a.pdf + ".classification.json"):
        try:
            os.unlink(a.pdf + ".classification.json")
        except OSError as e:
            raise MechanicError("sidecar-unwritable", detail=e.strerror or type(e).__name__)
    return json.dumps(out, sort_keys=True)


def main(argv=None):
    try:
        print(_run(sys.argv[1:] if argv is None else argv))
        return 0
    except MechanicError as e:
        log(json.dumps({"errors": [e.as_dict()]}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
