import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
START, END = "<!-- gilberto:index -->", "<!-- /gilberto:index -->"


def tree(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def mtimes(root):
    return {str(p.relative_to(root)): p.stat().st_mtime_ns for p in sorted(root.rglob("*")) if p.is_file()}


def put(root, rel, text="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


@pytest.fixture
def ivault(tmp_path):
    """2 topics (health, work), sources, promoted entity, _uncategorized, sidecar, no folder-notes."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "intelligence/intelligence.md", "---\ntype: intelligence-index\ntopics: []\ncreated: '2026-01-01'\nupdated: '2026-01-01'\n---\n\n# intelligence\n\nmine\n")
    put(root, "intelligence/health/acme/e2.md")
    put(root, "intelligence/health/acme/e1.md")
    put(root, "intelligence/health/acme/.e1.json", "{}")
    put(root, "intelligence/health/acme/acme.md")
    put(root, "intelligence/health/acme/notes.txt")
    put(root, "intelligence/health/acme/.hidden.md")
    put(root, "intelligence/health/beta/p/p.md")
    put(root, "intelligence/health/beta/empty/readme.txt")
    put(root, "intelligence/health/loose.md")
    put(root, "intelligence/work/acme/w1.md")
    put(root, "intelligence/_uncategorized/src/u1.md")
    put(root, "intelligence/_other/src/z.md")
    put(root, "intelligence/Bad_Dir/src/z.md")
    put(root, "intelligence/.hid/src/z.md")
    put(root, "intelligence/loose-root.md")
    return root


@pytest.fixture
def refresh(capsys, ivault):
    """refresh(*argv, root=ivault) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("refresh_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or ivault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
