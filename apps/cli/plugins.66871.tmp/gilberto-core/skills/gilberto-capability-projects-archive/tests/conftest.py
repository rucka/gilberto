import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("projects_archive_helpers", Path(__file__).resolve().parent / "archive_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["projects_archive_helpers"] = _helpers
_spec.loader.exec_module(_helpers)
SCRIPT, TEMPLATE, tree = _helpers.SCRIPT, _helpers.TEMPLATE, _helpers.tree


@pytest.fixture
def pvault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    tpl = root / "anatomy/templates/projects/note"
    tpl.mkdir(parents=True)
    (tpl / "note.md").write_text(TEMPLATE)
    src = root / "anatomy/playbooks/projects/sources"
    src.mkdir(parents=True)
    for sub in ("venture", "editorial", "personal"):
        (src / f"{sub}.md").write_text("---\ntype: anatomy-sources\n---\n")
    return root


@pytest.fixture
def snap():
    return tree


@pytest.fixture
def archive(capsys, pvault):
    """archive(*argv) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("projects_archive_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(pvault)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
