import json
import os
import subprocess
import sys

from as_helpers import PDF, SCRIPT, args, original, put


def test_subprocess_smoke(asvault):
    f = put(asvault, "_ingest/a.pdf", PDF)
    r = subprocess.run([sys.executable, str(SCRIPT), *args(file=str(f))], env={**os.environ, "GILBERTO_ROOT": str(asvault)}, capture_output=True, text=True)
    out = json.loads(r.stdout)
    assert r.returncode == 0 and out["status"] == "ok" and len(out["written"]) == 2
    assert original(asvault / "intelligence/health/acme/e1.md") == "[[intelligence/health/acme/_sources/e1.pdf]]"
