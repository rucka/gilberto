import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bw_helpers import load


@pytest.fixture
def mod():
    m = load()
    m.ensure = lambda backend, env, root: None  # adapters are stubbed; setup/ensure have their own tests
    return m


@pytest.fixture
def root(tmp_path):
    (tmp_path / "_ingest").mkdir()
    return tmp_path


@pytest.fixture
def run(mod, root, capsys):
    def go(*argv, env_root=None, env=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(env_root or root), **(env or {})})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return go


@pytest.fixture
def backends(mod):
    """Replace adapters with recording stubs: backends(name=(title, md) | Exception, ...) -> calls list."""
    calls = []

    def stub(name, outcome):
        def fetch(url, env):
            calls.append(name)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return fetch

    def set_(**outcomes):
        for name, outcome in outcomes.items():
            mod.ADAPTERS[name.replace("_", "-")] = stub(name.replace("_", "-"), outcome)
        return calls

    return set_
