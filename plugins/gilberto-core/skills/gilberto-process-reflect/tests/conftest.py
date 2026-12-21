import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("rf_helpers", Path(__file__).resolve().parent / "rf_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["rf_helpers"] = _h
_spec.loader.exec_module(_h)
SCRIPT, SEED, NOW, DAY, E1, E2, LINK_DAY_STUB, EVOLVE_STUB = _h.SCRIPT, _h.SEED, _h.NOW, _h.DAY, _h.E1, _h.E2, _h.LINK_DAY_STUB, _h.EVOLVE_STUB


@pytest.fixture
def rf_vault(tmp_path):
    root = tmp_path / "vault"
    pb = root / "anatomy" / "playbooks" / "reflect" / "day"
    pb.mkdir(parents=True)
    (pb / "core.md").write_text(SEED.read_text())
    (root / "journey").mkdir()
    for e in (E1, E2):
        (root / (e + ".md")).parent.mkdir(parents=True, exist_ok=True)
        (root / (e + ".md")).write_text(f"---\ntype: note\ncreated: '2026-03-05'\n---\n\n# {e}\n")
    return root


@pytest.fixture
def rf_skills(tmp_path):
    base = tmp_path / "plugins" / "x" / "skills"
    for name, src in (("gilberto-capability-journey-daily-link-day", LINK_DAY_STUB), ("gilberto-capability-anatomy-evolution-check", EVOLVE_STUB)):
        (base / name).mkdir(parents=True)
        (base / name / "script.py").write_text(src)
    core, skip = Path(SCRIPT).parent.parent, shutil.ignore_patterns("tests", "__pycache__")
    shutil.copytree(core / "_lib", base / "_lib", ignore=skip)
    shutil.copytree(core / "gilberto-capability-fetch", base / "gilberto-capability-fetch", ignore=skip)
    return tmp_path / "plugins"


@pytest.fixture
def rf_run(capsys, rf_vault, rf_skills):
    """reflect(*argv, env={}) -> (exit code, stdout JSON); in-process, clock fixed."""
    spec = importlib.util.spec_from_file_location("reflect_script", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, env=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(rf_vault), "GILBERTO_SKILLS_DIR": str(rf_skills), "GILBERTO_NOW": NOW, "STUB_ENTITIES": f"{E1},{E2}", **(env or {})})
        return code, json.loads(capsys.readouterr().out)

    return run


@pytest.fixture
def narrative(tmp_path):
    def put(text):
        p = tmp_path / "n.md"
        p.write_text(text)
        return f"--narrative-file={p}"

    return put
