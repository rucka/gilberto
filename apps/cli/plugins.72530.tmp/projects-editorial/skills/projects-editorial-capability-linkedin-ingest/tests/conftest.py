import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from li_helpers import FIX, OUT, SCRIPT


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("projects_editorial_linkedin_ingest", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def root(tmp_path):
    (tmp_path / "_ingest").mkdir()
    return tmp_path


@pytest.fixture
def drop(root):
    def go(name, as_name=None):
        shutil.copy(FIX / name, root / "_ingest" / (as_name or name))
        return f"_ingest/{as_name or name}"

    return go


@pytest.fixture
def run(mod, root, capsys):
    def go(*argv, env_root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(env_root or root)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return go


@pytest.fixture
def rows(root):
    def go():
        return json.loads((root / OUT).read_text())["rows"]

    return go
