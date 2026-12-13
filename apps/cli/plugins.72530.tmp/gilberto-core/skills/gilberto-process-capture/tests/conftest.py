import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("cap_helpers", Path(__file__).resolve().parent / "cap_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["cap_helpers"] = _h
_spec.loader.exec_module(_h)
SCRIPT, LINK_DAY_STUB, NOW, DAY, CURSOR, SAMPLE, transcript = _h.SCRIPT, _h.LINK_DAY_STUB, _h.NOW, _h.DAY, _h.CURSOR, _h.SAMPLE, _h.transcript


@pytest.fixture
def cap_vault(tmp_path):
    root = tmp_path / "vault"
    (root / "journey").mkdir(parents=True)
    return root


@pytest.fixture
def skills_dir(tmp_path):
    d = tmp_path / "plugins" / "x" / "skills" / "gilberto-capability-journey-daily-link-day"
    d.mkdir(parents=True)
    (d / "script.py").write_text(LINK_DAY_STUB)
    return tmp_path / "plugins"


@pytest.fixture
def tpath(tmp_path):
    return transcript(tmp_path / "sess-file.jsonl", SAMPLE)


@pytest.fixture
def tree():
    return lambda root: {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


@pytest.fixture
def capture(capsys, cap_vault, skills_dir):
    """capture(*argv, root=cap_vault, env={}) -> (exit code, stdout JSON, stderr); in-process, clock fixed."""
    spec = importlib.util.spec_from_file_location("capture_script", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None, env=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or cap_vault), "GILBERTO_SKILLS_DIR": str(skills_dir), "GILBERTO_NOW": NOW, **(env or {})})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    run.mod = mod
    return run
