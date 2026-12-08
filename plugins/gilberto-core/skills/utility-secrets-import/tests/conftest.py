import importlib.util
import json
from pathlib import Path

import pytest

from _lib import secrets

SCRIPT = Path(__file__).resolve().parent.parent / "script.py"


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setattr(secrets.shutil, "which", lambda _: None)
    return h


@pytest.fixture
def load():
    def go(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    return go


@pytest.fixture
def import_(capsys, home, load):
    """import_(*argv, env) -> (exit code, stdout JSON, stderr)."""
    mod = load("utility_secrets_import", SCRIPT)

    def run(*argv, env):
        capsys.readouterr()
        code = mod.main(list(argv), env)
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
