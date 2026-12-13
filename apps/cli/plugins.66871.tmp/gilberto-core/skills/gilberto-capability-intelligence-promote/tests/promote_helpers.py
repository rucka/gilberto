import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
SKILLS = SCRIPT.parents[1]
sys.path.insert(0, str(SKILLS))

ENTITY = '---\ntype: intelligence-note\ntopics: ["health"]\ncreated: "2026-01-01"\nupdated: "2026-01-01"\n---\n\n# E\n\nbody\n'


def tree(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def put(root, rel, data=ENTITY):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data)
    return p


def args(**over):
    a = {"topic": "health", "source": "acme", "entity": "e1"}
    a.update(over)
    return [f"--{k}={v}" for k, v in a.items() if v is not None]
