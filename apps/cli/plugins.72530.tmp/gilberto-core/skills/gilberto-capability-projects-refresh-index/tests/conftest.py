import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("projects_ri_helpers", Path(__file__).resolve().parent / "ri_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["projects_ri_helpers"] = _helpers
_spec.loader.exec_module(_helpers)
SCRIPT, put = _helpers.SCRIPT, _helpers.put


@pytest.fixture
def pvault(tmp_path):
    """subs venture (flat + promoted + noise), editorial, empty; _uncategorized; no folder-notes."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "projects/projects.md", "---\ntype: projects-index\ntopics: []\ncreated: '2026-01-01'\nupdated: '2026-01-01'\n---\n\n# projects\n\nmine\n")
    put(root, "projects/venture/e2.md")
    put(root, "projects/venture/e1.md")
    put(root, "projects/venture/p/p.md")
    put(root, "projects/venture/both.md")
    put(root, "projects/venture/both/both.md")
    put(root, "projects/venture/.e1.json", "{}")
    put(root, "projects/venture/.hidden.md")
    put(root, "projects/venture/notes.txt")
    put(root, "projects/venture/_draft.md")
    put(root, "projects/venture/venture.md")
    put(root, "projects/editorial/m1.md")
    put(root, "projects/empty/readme.txt")
    put(root, "projects/_uncategorized/u1.md")
    put(root, "projects/_other/z.md")
    put(root, "projects/Bad_Dir/z.md")
    put(root, "projects/.hid/z.md")
    put(root, "projects/loose.md")
    return root


@pytest.fixture
def refresh(capsys, pvault):
    """refresh(*argv, root=pvault) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("projects_refresh_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or pvault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
