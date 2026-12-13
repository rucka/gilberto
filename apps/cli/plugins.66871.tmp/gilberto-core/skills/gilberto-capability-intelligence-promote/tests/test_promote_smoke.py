import json
import os
import subprocess
import sys

from promote_helpers import SCRIPT, args


def test_subprocess_smoke(pvault):
    r = subprocess.run([sys.executable, str(SCRIPT), *args()], env={**os.environ, "GILBERTO_ROOT": str(pvault)}, capture_output=True, text=True)
    out = json.loads(r.stdout)
    assert r.returncode == 0 and out["status"] == "ok" and "intelligence/health/acme/e1/e1.md" in out["written"]
    assert set(out) == {"status", "written", "skipped", "errors"}
