import json
import os
import subprocess
import sys

from cap_helpers import CURSOR, DAY, SCRIPT


def sh(env, *argv):
    r = subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True, env={**os.environ, **env})
    return r.returncode, json.loads(r.stdout)


def test_read_then_write_subprocess(cap_vault, skills_dir, tpath, tmp_path):
    env = {"GILBERTO_ROOT": str(cap_vault), "GILBERTO_SKILLS_DIR": str(skills_dir), "GILBERTO_NOW": "2026-03-05T10:15:00"}
    code, out = sh(env, "read", tpath)
    assert code == 0 and out["status"] == "ok"
    f = tmp_path / "o.txt"
    f.write_text("learned Z\n")
    code, w = sh(env, "write", f"--transcript={tpath}", f"--to={out['to']}", f"--observations-file={f}")
    assert code == 0 and w["written"] == [DAY, CURSOR]
    assert "- learned Z" in (cap_vault / DAY).read_text()
    code, again = sh(env, "read", tpath)
    assert code == 0 and again["status"] == "skipped" and again["skipped"] == ["idempotent"]
