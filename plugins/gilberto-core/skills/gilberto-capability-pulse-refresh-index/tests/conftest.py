import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("pulse_ri_helpers", Path(__file__).resolve().parent / "ri_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["pulse_ri_helpers"] = _helpers
_spec.loader.exec_module(_helpers)
SCRIPT, put = _helpers.SCRIPT, _helpers.put


@pytest.fixture
def pvault(tmp_path):
    """subs wearable (flat + promoted + noise), medical, empty; _uncategorized; no folder-notes."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "pulse/pulse.md", "---\ntype: pulse-index\ntopics: []\ncreated: '2026-01-01'\nupdated: '2026-01-01'\n---\n\n# pulse\n\nmine\n")
    put(root, "pulse/wearable/e2.md")
    put(root, "pulse/wearable/e1.md")
    put(root, "pulse/wearable/p/p.md")
    put(root, "pulse/wearable/both.md")
    put(root, "pulse/wearable/both/both.md")
    put(root, "pulse/wearable/.e1.json", "{}")
    put(root, "pulse/wearable/.hidden.md")
    put(root, "pulse/wearable/notes.txt")
    put(root, "pulse/wearable/_draft.md")
    put(root, "pulse/wearable/wearable.md")
    put(root, "pulse/medical/m1.md")
    put(root, "pulse/empty/readme.txt")
    put(root, "pulse/_uncategorized/u1.md")
    put(root, "pulse/_other/z.md")
    put(root, "pulse/Bad_Dir/z.md")
    put(root, "pulse/.hid/z.md")
    put(root, "pulse/loose.md")
    return root


@pytest.fixture
def refresh(capsys, pvault):
    """refresh(*argv, root=pvault) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("pulse_refresh_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or pvault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
