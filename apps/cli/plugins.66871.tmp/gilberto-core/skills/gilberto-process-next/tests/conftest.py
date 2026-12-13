import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("next_helpers", Path(__file__).resolve().parent / "next_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["next_helpers"] = _h
_spec.loader.exec_module(_h)
SCRIPT = _h.SCRIPT


@pytest.fixture
def nvault(tmp_path):
    (tmp_path / "vault" / "journey").mkdir(parents=True)
    return tmp_path / "vault"


@pytest.fixture
def tree():
    return lambda root: {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


@pytest.fixture
def nxt(capsys, nvault):
    """nxt(*argv, root=nvault) -> (exit code, stdout JSON); in-process."""
    spec = importlib.util.spec_from_file_location("next_script", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(["rank", *argv], {"GILBERTO_ROOT": str(root or nvault)})
        return code, json.loads(capsys.readouterr().out)

    return run
