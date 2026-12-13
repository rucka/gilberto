from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
REFRESH_INDEX = SCRIPT.parents[1] / "gilberto-capability-intelligence-refresh-index" / "script.py"


def put(root, rel, text="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def ent(created=None, updated=None):
    lines = [f"{k}: '{v}'" for k, v in (("created", created), ("updated", updated)) if v]
    return "---\n" + "\n".join(lines) + "\n---\n\nbody\n"
