import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "script.py"
SKILLS = HERE.parents[1]
sys.path.insert(0, str(SKILLS))
sys.path.insert(0, str(SKILLS / "_browser" / "tests"))  # mcp_stub
CORE = HERE.parents[3] / "gilberto-core" / "skills"
sys.path.insert(0, str(CORE))
ARTICLE = (CORE / "utility-download-html" / "tests" / "fixtures" / "article.html").read_bytes()
URL = "https://blog.example.com/posts/slow-mornings"


class Resp:
    """Stub HTTP response for the real utility-download-html."""

    def __init__(self, body=ARTICLE, status=200, ctype="text/html; charset=utf-8"):
        self.status, self.body, self.headers = status, body, {"Content-Type": ctype}

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def core_proc(opener):
    """Stub for `_browser.proc.run` that runs the REAL core utility-download-html in-process, only its network stubbed."""

    def run(argv, timeout, env=None):
        spec = importlib.util.spec_from_file_location("core_download_html", CORE / "utility-download-html" / "script.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m._resolve = lambda host: ["93.184.216.34"]
        m._open = opener
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = m.main(argv[2:], env)
        return code, buf.getvalue(), ""

    return run


def load():
    spec = importlib.util.spec_from_file_location("utility_browse", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m
