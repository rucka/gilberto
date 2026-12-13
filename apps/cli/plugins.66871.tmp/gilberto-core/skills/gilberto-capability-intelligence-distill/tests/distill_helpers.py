import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "script.py"
FAKE = HERE / "fixtures" / "fake_summarize.py"
GOLDEN = json.loads((HERE / "fixtures" / "scan_golden.json").read_text())
DAY = "2026-12-01"


def result(**kw):
    return {"date": DAY, "claims": [], "contradictions": [], "todos": [], **kw}
