import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("surface_helpers", Path(__file__).resolve().parent / "surface_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["surface_helpers"] = _h
_spec.loader.exec_module(_h)
SKILL, note_rel, playbook, put, NOTE = _h.SKILL, _h.note_rel, _h.playbook, _h.put, _h.NOTE


@pytest.fixture
def svault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey"):
        (root / d).mkdir(parents=True)
    playbook(root)
    put(root, note_rel(), NOTE)
    return root


@pytest.fixture
def surface(capsys, svault):
    """surface(*argv, root=svault) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("surface_script", SKILL / "script.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or svault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    run.mod = mod
    return run
