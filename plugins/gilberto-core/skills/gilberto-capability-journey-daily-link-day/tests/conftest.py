import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("ld_helpers", Path(__file__).resolve().parent / "ld_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["ld_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, DAY_TEMPLATE, put = _helpers.SCRIPT, _helpers.DAY_TEMPLATE, _helpers.put


@pytest.fixture
def dvault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "anatomy/templates/journey/day/day.md", DAY_TEMPLATE)
    return root


@pytest.fixture
def linkday(capsys, dvault):
    """linkday(*argv, root=dvault) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("link_day", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or dvault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
