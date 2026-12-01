import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("evo_helpers", Path(__file__).resolve().parent / "evo_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["evo_helpers"] = _h
_spec.loader.exec_module(_h)
SCRIPT, PLUGINS, TOPICS, PREFS, NOTE, put, note_rel = _h.SCRIPT, _h.PLUGINS, _h.TOPICS, _h.PREFS, _h.NOTE, _h.put, _h.note_rel


@pytest.fixture
def evo_vault(tmp_path):
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network", "anatomy"):
        (root / d).mkdir(parents=True)
    put(root, "anatomy/topics.md", TOPICS)
    put(root, "anatomy/preferences.md", PREFS)
    put(root, "anatomy/playbooks/structure/intelligence-ingested/core.md", '---\nevent: "intelligence-ingested"\n---\n')
    put(root, note_rel(10), NOTE)
    return root


@pytest.fixture
def evolve(capsys, evo_vault):
    """evolve(*argv, root=evo_vault, env={}) -> (exit code, stdout JSON, stderr); in-process."""
    spec = importlib.util.spec_from_file_location("evolution_check_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None, env=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or evo_vault), "GILBERTO_SKILLS_DIR": str(PLUGINS), **(env or {})})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return run
