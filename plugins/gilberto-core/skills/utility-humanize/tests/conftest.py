import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "script.py"


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("utility_humanize", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def run(mod, capsys, monkeypatch, tmp_path):
    def go(*argv, stdin=None, root=None):
        if root is None:
            monkeypatch.delenv("GILBERTO_ROOT", raising=False)
        else:
            monkeypatch.setenv("GILBERTO_ROOT", str(root))
        if stdin is not None:
            data = stdin if isinstance(stdin, bytes) else stdin.encode()
            monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="surrogateescape"))
        capsys.readouterr()
        code = mod.main(list(argv))
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return go


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "anatomy").mkdir()
    return tmp_path
