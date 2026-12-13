import json
import os
import sys
import tempfile

from _lib import frontmatter
from _lib.connector import ConnectorError
from _lib.result import MechanicError

from . import CORE_SKILLS, proc

TIMEOUT = 60  # per-backend timeouts stay under the 120s capability-fetch kill


def _script():
    if not CORE_SKILLS:
        raise ConnectorError("provider", reason="core skills not found (set GILBERTO_CORE_SKILLS)")
    path = os.path.join(CORE_SKILLS, "utility-download-html", "script.py")
    if not os.path.isfile(path):
        raise ConnectorError("provider", reason="utility-download-html not found")
    return path


def _error(err, url):
    """`utility-download-html` error entry -> the error this skill raises (auth = HTTP 401/403)."""
    code, status = err.get("code"), err.get("status")
    if code == "NO_CONTENT":
        return MechanicError("NO_CONTENT", url=url)
    if code == "INVALID_URL":
        return MechanicError("INVALID_URL", **{k: v for k, v in err.items() if k != "code"})
    if code == "FETCH_FAILED" and status in (401, 403):
        return ConnectorError("auth", status=status)
    if code == "FETCH_FAILED" and status in (404, 410):
        return ConnectorError("not-found", status=status)
    if code == "FETCH_FAILED" and status == 429:
        return ConnectorError("rate-limit", status=status)
    return ConnectorError("provider", reason=str(err.get("reason") or code or "download-html failed").lower()[:200])


def fetch(url, env):
    """Static fetch through the core utility (sibling subprocess, private temp vault) -> (title, markdown)."""
    script = _script()
    with tempfile.TemporaryDirectory(prefix="gilberto-browse-") as tmp:
        os.mkdir(os.path.join(tmp, "_ingest"))
        code, out, _ = proc.run([sys.executable, script, "--url", url], TIMEOUT, {**env, "GILBERTO_ROOT": tmp})
        try:
            res = json.loads(out)
        except ValueError:
            raise ConnectorError("provider", reason="download-html returned unreadable output")
        written = res.get("written") if isinstance(res, dict) else None
        if code == 0 and written:
            with open(os.path.join(tmp, written[0]), encoding="utf-8") as f:
                fm, body = frontmatter.parse(f.read())
            return str(fm.get("title") or ""), body
        errors = res.get("errors") if isinstance(res, dict) else None
        raise _error(errors[0] if errors and isinstance(errors[0], dict) else {}, url)
