import importlib.util
import json
import sys
from pathlib import Path

import pytest

from _lib import secrets

SCRIPT = Path(__file__).resolve().parent.parent / "script.py"
PW = "correct horse battery"


@pytest.fixture
def bundle_home(tmp_path, monkeypatch):
    h = tmp_path / "bundle_home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setattr(secrets.shutil, "which", lambda _: None)
    return h


@pytest.fixture
def bundle_vault(tmp_path):
    """Vault dir beside bundle_home and the bundle files."""
    v = tmp_path / "bundle_vault"
    (v / "me").mkdir(parents=True)
    (v / "anatomy").mkdir()
    return v


@pytest.fixture
def export(capsys, bundle_vault, bundle_home):
    """export(*argv, env=None) -> (exit code, stdout JSON, stderr); GILBERTO_ROOT=vault, passphrase via env."""
    spec = importlib.util.spec_from_file_location("utility_secrets_export", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, env=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(bundle_vault), "GILBERTO_BUNDLE_PASSPHRASE": PW} if env is None else env)
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
