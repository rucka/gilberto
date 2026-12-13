from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
START, END = "<!-- gilberto:index -->", "<!-- /gilberto:index -->"


def tree(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def mtimes(root):
    return {str(p.relative_to(root)): p.stat().st_mtime_ns for p in sorted(root.rglob("*")) if p.is_file()}


def put(root, rel, text="x\n", binary=False):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text) if binary else p.write_text(text)
    return p
