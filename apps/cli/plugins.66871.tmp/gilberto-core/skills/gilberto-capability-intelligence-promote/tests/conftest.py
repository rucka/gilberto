import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("promote_helpers", Path(__file__).resolve().parent / "promote_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["promote_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, put, tree = _helpers.SCRIPT, _helpers.put, _helpers.tree


@pytest.fixture
def pvault(tmp_path):
    """flat e1, flat e2 (+ sibling p already promoted), _uncategorized flat entity, _sources file, empty-source topic."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "intelligence/health/acme/e1.md")
    put(root, "intelligence/health/acme/e2.md")
    put(root, "intelligence/health/acme/p/p.md")
    put(root, "intelligence/health/acme/_sources/e1.pdf", "pdf")
    put(root, "intelligence/_uncategorized/acme/u.md")
    return root


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("promote_cap", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def promote(capsys, pvault, mod):
    """promote(*argv) -> (exit code, stdout JSON, stderr); in-process."""

    def run(*argv):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(pvault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
