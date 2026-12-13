import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("rs_helpers", Path(__file__).resolve().parent / "rs_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["rs_helpers"] = _helpers
_spec.loader.exec_module(_helpers)
SCRIPT, REFRESH_INDEX, put, ent = _helpers.SCRIPT, _helpers.REFRESH_INDEX, _helpers.put, _helpers.ent


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def svault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "intelligence/intelligence.md", "---\ntype: intelligence-index\ncreated: '2026-01-01'\nupdated: '2026-01-01'\n---\n\n# intelligence\n\nmine\n")
    put(root, "intelligence/fresh/s/a.md", ent("2026-06-01", "2026-06-20"))
    put(root, "intelligence/fresh/s/b.md", ent("2026-05-01"))
    put(root, "intelligence/old/s/c.md", ent("2026-01-10", "2026-02-01"))
    put(root, "intelligence/old/t/p/p.md", ent("2026-03-01"))
    put(root, "intelligence/empty/readme.txt")
    put(root, "intelligence/_uncategorized/u/u1.md", ent("2026-07-01"))
    return root


@pytest.fixture
def state(capsys, svault):
    """state(*argv, root=svault) -> (exit code, stdout JSON, stderr); in-process."""
    mod = _load(SCRIPT, "refresh_state_cap")

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or svault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run


@pytest.fixture
def index_run(capsys, svault):
    mod = _load(REFRESH_INDEX, "refresh_index_for_state")

    def run():
        capsys.readouterr()
        assert mod.main([], {"GILBERTO_ROOT": str(svault)}) == 0
        capsys.readouterr()

    return run
