import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("distill_helpers", HERE / "distill_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["distill_helpers"] = _h  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_h)
SCRIPT, FAKE, GOLDEN = _h.SCRIPT, _h.FAKE, _h.GOLDEN


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    return root


@pytest.fixture
def mod():
    sys.path.insert(0, str(HERE.parent.parent))
    spec = importlib.util.spec_from_file_location("distill_cap", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.SUMMARIZE = str(FAKE)
    return m


@pytest.fixture
def env(vault):
    return {"GILBERTO_ROOT": str(vault), "FAKE_TOPICS": json.dumps(GOLDEN["topics"])}


@pytest.fixture
def run(capsys, mod, env):
    """run(*argv, stdin=None, env=...) -> (exit code, stdout text, parsed stdout JSON); in-process."""

    def go(*argv, stdin=None, **over):
        capsys.readouterr()
        code = mod.main(list(argv), {**env, **over}, stdin if stdin is not None else "")
        out = capsys.readouterr().out
        return code, out, json.loads(out)

    return go

