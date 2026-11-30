import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("as_helpers", Path(__file__).resolve().parent / "as_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["as_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, put, tree = _helpers.SCRIPT, _helpers.put, _helpers.tree


@pytest.fixture
def asvault(tmp_path):
    """flat entity health/acme/e1, promoted health/acme/p, _uncategorized/acme/u, file outside vault."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "intelligence/health/acme/e1.md")
    put(root, "intelligence/health/acme/p/p.md")
    put(root, "intelligence/_uncategorized/acme/u.md")
    return root


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("archive_source_cap", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def asource(capsys, asvault, mod):
    """asource(*argv) -> (exit code, stdout JSON, stderr); in-process."""

    def run(*argv):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(asvault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
