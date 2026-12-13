import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("sm_helpers", Path(__file__).resolve().parent / "sm_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["sm_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, note, put = _helpers.SCRIPT, _helpers.note, _helpers.put


@pytest.fixture
def svault(tmp_path):
    """2 topics, promoted entity, _uncategorized, entities in/out of window, missing/bad dates, non-UTF-8."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    h = "intelligence/health/acme/"
    put(root, h + "e-in.md", note("2026-03-10", "2026-03-12", title="In Window", tags=["a", "b"]))
    put(root, h + "e-head.md", note("2026-03-01", "2026-03-11"))
    put(root, h + "e-created.md", note("2026-03-10", "2026-04-01", body="no heading\n"))
    put(root, h + "e-updated.md", note("2026-01-01", "2026-03-12"))
    put(root, h + "e-out.md", note("2026-01-01", "2026-01-02"))
    put(root, h + "e-tie.md", note("2026-03-01", "2026-03-11"))
    put(root, h + "p/p.md", note("2026-03-12", "2026-03-12", title="Promoted"))
    put(root, h + "acme.md", note("2026-03-11", "2026-03-11"))
    put(root, h + "nodates.md", "# no frontmatter\n")
    put(root, h + "baddate.md", note("nope", "2026-13-45"))
    put(root, h + "binary.md", b"---\n\xff\xfe\n---\n")
    put(root, "intelligence/health/beta/b1.md", note("2026-03-11", "2026-03-11", title="Beta"))
    put(root, "intelligence/work/acme/w1.md", note("2026-03-10", "2026-03-10", title="Work"))
    put(root, "intelligence/_uncategorized/src/u1.md", note("2026-03-12", "2026-03-12", title="Loose"))
    put(root, "intelligence/health/health.md", note("2026-03-12", "2026-03-12"))
    return root


@pytest.fixture
def summarize(capsys, svault):
    """summarize(*argv, root=svault) -> (exit code, stdout JSON); in-process."""
    spec = importlib.util.spec_from_file_location("summarize_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or svault)})
        return code, json.loads(capsys.readouterr().out)

    return run
