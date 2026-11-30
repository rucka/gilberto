import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("st_helpers", Path(__file__).resolve().parent / "st_helpers.py")
_h = importlib.util.module_from_spec(_spec)
sys.modules["st_helpers"] = _h  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_h)
SEED, PLUGINS, PDF, structure, tree = _h.SEED, _h.PLUGINS, _h.PDF, _h.structure, _h.tree


@pytest.fixture
def tree_of():
    return tree


@pytest.fixture
def root(tmp_path):
    """Fresh vault from the bootstrap seed (skeleton + anatomy) with topic `health` registered."""
    r = tmp_path / "vault"
    shutil.copytree(SEED / "skeleton", r)
    shutil.copytree(SEED / "anatomy", r / "anatomy")
    for p in r.rglob("*.md"):
        p.write_text(p.read_text().replace("{{DATE}}", "2026-01-01"))
    with open(r / "anatomy" / "topics.md", "a") as f:
        f.write("| health | body |\n")
    return r


@pytest.fixture
def env(root, tmp_path):
    return {"GILBERTO_ROOT": str(root), "GILBERTO_SKILLS_DIR": str(PLUGINS), "HOME": str(tmp_path / "home")}


@pytest.fixture
def item(root):
    """item(name, pillar='intelligence', data=PDF, sidecar=True) -> loose file as ingest archives it."""

    def put(name, pillar="intelligence", data=PDF, sidecar=True):
        p = root / pillar / name
        p.write_bytes(data)
        if sidecar:
            (root / pillar / f"{name}.ingest.json").write_text(json.dumps({"source": f"_ingest/{name}", "pillar": pillar, "confidence": 0.9}) + "\n")
        return p

    return put


@pytest.fixture
def run(env, capsys):
    """run(*argv, env=env) -> (exit code, stdout JSON); in-process."""

    def go(*argv, env=env):
        capsys.readouterr()
        code = structure.main(list(argv), env)
        return code, json.loads(capsys.readouterr().out)

    return go


@pytest.fixture
def playbook(root):
    """playbook(rel, dispatch_to, **fm) writes anatomy/playbooks/structure/<rel>."""

    def put(rel, dispatch_to, raw=None):
        p = root / "anatomy/playbooks/structure" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        event = rel.removesuffix(".md").split("/")[0]  # frontmatter event must equal the event folder (resolver AC5)
        p.write_text(raw if raw is not None else f"---\nevent: \"{event}\"\ntriggers: []\ndispatch_to: {json.dumps(dispatch_to)}\nsilence_learned: []\n---\n\n# x\n")
        return p

    return put
