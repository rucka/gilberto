import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("ps_helpers", Path(__file__).resolve().parent / "sm_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["sm_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)
SCRIPT, note, put = _helpers.SCRIPT, _helpers.note, _helpers.put


@pytest.fixture
def pvault(tmp_path):
    """3 subs, promoted entity, _uncategorized, sensitive tag, in/out of window, missing/bad dates, non-UTF-8."""
    root = tmp_path / "vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "pulse/wearable/w-in.md", note("2026-03-10", "2026-03-12", title="Sleep", type_="metric", tags=["oura", "sleep"]))
    put(root, "pulse/wearable/w-created.md", note("2026-03-10", "2026-04-01", body="no heading\n"))
    put(root, "pulse/wearable/w-updated.md", note("2026-01-01", "2026-03-12"))
    put(root, "pulse/wearable/w-tie.md", note("2026-03-01", "2026-03-11"))
    put(root, "pulse/wearable/w-head.md", note("2026-03-01", "2026-03-11"))
    put(root, "pulse/wearable/w-out.md", note("2026-01-01", "2026-01-02"))
    put(root, "pulse/wearable/p/p.md", note("2026-03-12", "2026-03-12", title="Promoted"))
    put(root, "pulse/wearable/wearable.md", note("2026-03-11", "2026-03-11"))
    put(root, "pulse/wearable/_index.md", note("2026-03-11", "2026-03-11"))
    put(root, "pulse/wearable/nodates.md", "# no frontmatter\n")
    put(root, "pulse/wearable/baddate.md", note("nope", "2026-13-45"))
    put(root, "pulse/wearable/binary.md", b"---\n\xff\xfe\n---\n")
    put(root, "pulse/medical/m1.md", note("2026-03-11", "2026-03-11", title="Blood panel", type_="lab",
                                          tags=["lipids"], body="\n# SECRET-HEADING\n\nLDL 190 SECRET-BODY\n"))
    put(root, "pulse/medical/m2.md", note("2026-03-10", "2026-03-10", body="\n# SECRET-HEADING-2\n\nSECRET-BODY-2\n"))
    put(root, "pulse/ratko/r1.md", note("2026-03-12", "2026-03-12", title="Walk"))
    put(root, "pulse/ratko/r-sens.md", note("2026-03-11", "2026-03-11", title="Vet visit", tags=["sensitive", "vet"],
                                            body="\n# SECRET-VET\n\nSECRET-VET-BODY\n"))
    put(root, "pulse/_uncategorized/u1.md", note("2026-03-12", "2026-03-12", title="Loose"))
    return root


@pytest.fixture
def summarize(capsys, pvault):
    """summarize(*argv, root=pvault) -> (exit code, stdout JSON); in-process."""
    spec = importlib.util.spec_from_file_location("pulse_summarize_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv, root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root or pvault)})
        return code, json.loads(capsys.readouterr().out)

    return run
