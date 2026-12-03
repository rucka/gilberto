import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("act_helpers", Path(__file__).resolve().parent / "act_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["act_helpers"] = _h  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_h)
SCRIPT, NOW, DAY, DAY_TEMPLATE, LINKS, FAKE = _h.SCRIPT, _h.NOW, _h.DAY, _h.DAY_TEMPLATE, _h.LINKS, _h.FAKE


@pytest.fixture
def avault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    _h.put(root, "anatomy/templates/journey/day/day.md", DAY_TEMPLATE)
    return root


@pytest.fixture
def uskills(tmp_path):
    d = tmp_path / "skills" / "utility-fake"
    d.mkdir(parents=True)
    (d / "script.py").write_text(FAKE)
    return tmp_path / "skills"


@pytest.fixture
def fake_log(tmp_path):
    return tmp_path / "fake.log"


@pytest.fixture
def tree():
    return lambda root: {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


@pytest.fixture
def act_mod():
    spec = importlib.util.spec_from_file_location("act_script", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def act(capsys, avault, uskills, fake_log, act_mod):
    """act(*argv, root=avault, env={}) -> (exit code, stdout JSON, stderr); in-process, clock fixed."""

    def run(*argv, root=None, env=None):
        capsys.readouterr()
        e = {"GILBERTO_ROOT": str(root or avault), "GILBERTO_SKILLS_DIR": str(uskills), "GILBERTO_NOW": NOW, "FAKE_LOG": str(fake_log), **(env or {})}
        code = act_mod.main(list(argv), e)
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
