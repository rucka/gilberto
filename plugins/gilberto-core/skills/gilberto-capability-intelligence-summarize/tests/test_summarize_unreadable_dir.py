import errno
import json
import os
import subprocess
import sys

import pytest
from sm_helpers import SCRIPT

W = ("--since=2026-03-10", "--until=2026-03-12")
SRC = "intelligence/health/beta"
TOPIC = "intelligence/work"


def _listed(out):
    return sorted(e["entity"] for t in out["topics"] for s in t["sources"] for e in s["entities"])


def _scandir_failing(monkeypatch, suffix, err):
    real = os.scandir

    def fake(path="."):
        if str(path).replace(os.sep, "/").endswith(suffix):
            raise err
        return real(path)

    monkeypatch.setattr(os, "scandir", fake)


def _check(out, path):
    assert out["status"] == "ok" and out["errors"] == []
    assert {s["path"]: s["reason"] for s in out["skipped"]}.get(path) == "UNREADABLE"


@pytest.mark.parametrize("err", [
    PermissionError(errno.EACCES, "denied"),
    OSError(errno.EIO, "io error"),
])
def test_unreadable_source_dir_skipped_run_continues(summarize, monkeypatch, err):
    _scandir_failing(monkeypatch, SRC, err)
    code, out = summarize(*W)
    assert code == 0
    _check(out, SRC)
    assert "b1" not in _listed(out)
    assert {"e-created", "e-updated", "w1", "u1"} <= set(_listed(out))


def test_unreadable_topic_dir_skipped_run_continues(summarize, monkeypatch):
    _scandir_failing(monkeypatch, TOPIC, PermissionError(errno.EACCES, "denied"))
    code, out = summarize(*W)
    assert code == 0
    _check(out, TOPIC)
    assert "w1" not in _listed(out)
    assert {"e-created", "b1", "u1"} <= set(_listed(out))


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="chmod 000 not enforced")
@pytest.mark.parametrize("rel", [SRC, TOPIC])
def test_chmod_000_dir_subprocess(svault, rel):
    target = svault / rel
    target.chmod(0)
    try:
        p = subprocess.run([sys.executable, str(SCRIPT), *W], capture_output=True, text=True,
                           env={**os.environ, "GILBERTO_ROOT": str(svault)})
    finally:
        target.chmod(0o755)
    assert p.returncode == 0 and "Traceback" not in p.stderr
    out = json.loads(p.stdout)
    _check(out, rel)
    assert "e-updated" in _listed(out)
