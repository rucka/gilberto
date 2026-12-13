import errno
import json
import os
import subprocess
import sys

import pytest
from sm_helpers import SCRIPT

W = ("--since=2026-03-10", "--until=2026-03-12")


def _reported(out):
    errs = [e.get("code") for e in out["errors"]]
    skips = [s["reason"] for s in out["skipped"] if s["path"] == "intelligence"]
    return "UNREADABLE" in errs or "UNREADABLE" in skips


def _check(out):
    assert out["status"] in ("ok", "error")
    assert _reported(out), out


def test_unreadable_pillar_listing_json_not_traceback(summarize, monkeypatch):
    real = os.scandir

    def fake(path="."):
        if str(path).replace(os.sep, "/").endswith("/intelligence"):
            raise PermissionError(errno.EACCES, "denied")
        return real(path)

    monkeypatch.setattr(os, "scandir", fake)
    code, out = summarize(*W)
    assert code in (0, 1)
    _check(out)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="chmod 000 not enforced")
def test_chmod_000_pillar_subprocess(svault):
    target = svault / "intelligence"
    target.chmod(0)
    try:
        p = subprocess.run([sys.executable, str(SCRIPT), *W], capture_output=True, text=True,
                           env={**os.environ, "GILBERTO_ROOT": str(svault)})
    finally:
        target.chmod(0o755)
    assert "Traceback" not in p.stderr
    out = json.loads(p.stdout)
    assert (p.returncode == 0) == (out["status"] == "ok")
    _check(out)
