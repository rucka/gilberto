import errno
import json
import os
import subprocess
import sys

import pytest
from sm_helpers import SCRIPT

W = ("--since=2026-03-10", "--until=2026-03-12")
LOCKED = "intelligence/health/acme/e-in.md"


def _listed(out):
    return sorted(e["entity"] for t in out["topics"] for s in t["sources"] for e in s["entities"])


def _open_failing(monkeypatch, err):
    real = open

    def fake(path, *a, **k):
        if str(path).endswith(LOCKED):
            raise err
        return real(path, *a, **k)

    monkeypatch.setattr("builtins.open", fake)


@pytest.mark.parametrize("err", [
    PermissionError(errno.EACCES, "denied"),
    OSError(errno.EIO, "offline placeholder"),
])
def test_unreadable_entity_skipped_run_continues(summarize, monkeypatch, err):
    _open_failing(monkeypatch, err)
    code, out = summarize(*W)
    assert code == 0 and out["status"] == "ok" and out["errors"] == []
    skipped = {s["path"]: s["reason"] for s in out["skipped"]}
    assert isinstance(skipped.get(LOCKED), str) and skipped[LOCKED]
    assert skipped["intelligence/health/acme/binary.md"] == "INVALID_ENCODING"
    assert "e-in" not in _listed(out)
    assert {"e-created", "e-updated", "w1", "b1"} <= set(_listed(out))


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="chmod 000 not enforced")
def test_chmod_000_entity_subprocess(svault):
    target = svault / LOCKED
    target.chmod(0)
    try:
        p = subprocess.run([sys.executable, str(SCRIPT), *W], capture_output=True, text=True,
                           env={**os.environ, "GILBERTO_ROOT": str(svault)})
    finally:
        target.chmod(0o644)
    assert p.returncode == 0 and "Traceback" not in p.stderr
    out = json.loads(p.stdout)
    assert out["status"] == "ok"
    assert LOCKED in [s["path"] for s in out["skipped"]]
    assert "e-updated" in _listed(out)
