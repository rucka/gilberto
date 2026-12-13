import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("ri_helpers", Path(__file__).resolve().parent / "ri_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["ri_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, put = _helpers.SCRIPT, _helpers.put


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


@pytest.fixture
def svault(tmp_path):
    """threshold 3; topic big (dated + undated sources, multi-level), small, _uncategorized overflow, user source note."""
    root = tmp_path / "svault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "anatomy/preferences.md", "# P\n\n## Thresholds\n\n- `index-max-entries: 3` — x\n")
    for s in ("2026-01-01-a", "2026-01-02-a", "2026-02-01-a", "2026-02-02-a", "2026-02-03-a", "2026-02-04-a"):
        put(root, f"intelligence/big/tg/{s}.md")
    put(root, "intelligence/big/tg/tg.md", "---\ntype: intelligence-index\nconnectors: [\"x\"]\nupdated: '2026-01-01'\n---\n\n# tg\n\nuser top\n")
    put(root, "intelligence/big/notes/n1.md")
    put(root, "intelligence/big/notes/_draft.md")
    put(root, "intelligence/small/s/a.md")
    put(root, "intelligence/small/s/b.md")
    for i in range(1, 5):
        put(root, f"intelligence/_uncategorized/u/x{i}.md")
    return root
