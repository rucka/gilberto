import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("pj_helpers", Path(__file__).resolve().parent / "sm_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["sm_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, note, put = _helpers.SCRIPT, _helpers.note, _helpers.put


@pytest.fixture
def pvault(tmp_path):
    """3 subs, promoted entity, _uncategorized, status present/absent, in/out of window, missing/bad dates, non-UTF-8."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "projects/venture/v-in.md", note("2026-03-10", "2026-03-12", title="Launch", type_="project", tags=["go", "q1"], status="active"))
    put(root, "projects/venture/v-created.md", note("2026-03-10", "2026-04-01", body="no heading\n"))
    put(root, "projects/venture/v-updated.md", note("2026-01-01", "2026-03-12", status="paused"))
    put(root, "projects/venture/v-tie.md", note("2026-03-01", "2026-03-11"))
    put(root, "projects/venture/v-head.md", note("2026-03-01", "2026-03-11"))
    put(root, "projects/venture/v-out.md", note("2026-01-01", "2026-01-02"))
    put(root, "projects/venture/p/p.md", note("2026-03-12", "2026-03-12", title="Promoted", status="done"))
    put(root, "projects/venture/venture.md", note("2026-03-11", "2026-03-11"))
    put(root, "projects/venture/_index.md", note("2026-03-11", "2026-03-11"))
    put(root, "projects/venture/nodates.md", "# no frontmatter\n")
    put(root, "projects/venture/baddate.md", note("nope", "2026-13-45"))
    put(root, "projects/venture/binary.md", b"---\n\xff\xfe\n---\n")
    put(root, "projects/editorial/e1.md", note("2026-03-12", "2026-03-12", title="Newsletter", status="active"))
    put(root, "projects/editorial/e2.md", note("2026-03-11", "2026-03-11", title="Book"))
    put(root, "projects/_uncategorized/u1.md", note("2026-03-12", "2026-03-12", title="Loose"))
    return root


@pytest.fixture
def summarize(capsys, pvault):
    """summarize(*argv, root=pvault) -> (exit code, stdout JSON); in-process."""
    spec = importlib.util.spec_from_file_location("projects_summarize_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or pvault)})
        return code, json.loads(capsys.readouterr().out)

    return run
