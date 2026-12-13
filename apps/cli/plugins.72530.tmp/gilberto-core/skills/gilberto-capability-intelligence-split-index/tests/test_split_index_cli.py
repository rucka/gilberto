import importlib.util
import json
import os
import subprocess
import sys

import pytest
from si_helpers import SCRIPT

REFRESH = SCRIPT.parents[1] / "gilberto-capability-intelligence-refresh-index" / "script.py"


def put(root, rel, text="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "v"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "anatomy/preferences.md", "## Thresholds\n\n`index-max-entries: 2`\n")
    for e in ("a1", "a2", "b1", "b2", "c"):
        put(root, f"intelligence/t/s/{e}.md")
    return root


def run(script, root, *args):
    p = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, env={**os.environ, "GILBERTO_ROOT": str(root)})
    return p.returncode, json.loads(p.stdout), p.stderr


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_split_index_equals_refresh_index(vault, tmp_path):
    import shutil

    twin = tmp_path / "twin"
    shutil.copytree(vault, twin)
    code, out, _ = run(SCRIPT, vault)
    code2, out2, _ = run(REFRESH, twin)
    assert code == code2 == 0 and set(out) == {"status", "written", "skipped", "errors"}
    assert out == out2 and out["status"] == "ok"
    a, b = snapshot(vault), snapshot(twin)
    assert a.keys() == b.keys() and "intelligence/t/s/_index/a.md" in a


def test_cross_idempotent_both_ways(vault):
    run(SCRIPT, vault)
    code, out, err = run(REFRESH, vault)
    assert out["status"] == "skipped" and out["written"] == [] and "skipped (idempotent)" in err
    run(REFRESH, vault)
    assert run(SCRIPT, vault)[1]["status"] == "skipped"


def test_unknown_flag_invalid_args(vault):
    code, out, _ = run(SCRIPT, vault, "--nope")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_prog_name_in_usage(vault):
    spec = importlib.util.spec_from_file_location("split_cli", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main([], {"GILBERTO_ROOT": str(vault)}) == 0
