import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_helpers import DOCS, SCRIPT, blank_pdf, encrypted_pdf, make_pdf


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("utility_classify_medical", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def pdf(tmp_path):
    def go(name, kind):
        p = tmp_path / name
        if kind == "blank":
            p.write_bytes(blank_pdf())
        elif kind == "encrypted":
            p.write_bytes(encrypted_pdf())
        elif kind == "corrupt":
            p.write_bytes(b"%PDF-1.4\nnot really a pdf\n")
        else:
            p.write_bytes(make_pdf(DOCS[kind]))
        return p

    return go


@pytest.fixture
def run(mod, capsys):
    def go(*argv):
        capsys.readouterr()
        code = mod.main(list(argv))
        out = capsys.readouterr()
        return code, out.out, out.err

    return go


@pytest.fixture
def classify(run):
    def go(path, *extra):
        code, out, err = run("classify", str(path), *extra)
        assert code == 0, err
        return json.loads(out)

    return go
