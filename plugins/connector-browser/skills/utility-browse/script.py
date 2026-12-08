import datetime
import os
import re
import sys
import unicodedata
from urllib.parse import urlsplit

_SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _SKILLS)

try:
    import _browser  # noqa: E402,F401  (puts core `_lib` on sys.path)
    from _lib import frontmatter, result, validate, vault_io  # noqa: E402
    from _lib.atomic_write import atomic_write  # noqa: E402
    from _lib.connector import ConnectorError  # noqa: E402
    from _lib.result import MechanicError  # noqa: E402
    from _lib.url_validate import validate_url  # noqa: E402

    from _browser import agent_browser, browseros, download_html, setup  # noqa: E402
    from _browser.select import CHOICES, select_backend  # noqa: E402
except ImportError:
    import json

    print(json.dumps({"status": "error", "written": [], "skipped": [], "errors": [{"code": "provider", "reason": "core _lib not found (set GILBERTO_CORE_SKILLS)"}]}))
    sys.exit(1)

OUT = "_ingest"
CHECKED = ("download-html", "agent-browser", "browseros")
TYPE = "intelligence-source"
ensure = setup.ensure  # tests replace it; the real one reads preferences + the CLI
ADAPTERS = {"download-html": download_html.fetch, "agent-browser": agent_browser.fetch, "browseros": browseros.fetch}


def _parse(argv):
    p = result.ArgParser(prog="utility-browse")
    p.add_argument("--url")
    p.add_argument("--backend", default="auto", choices=CHOICES)
    p.add_argument("--needs-login", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--setup", nargs="?", const="", choices=("", *setup.CONFIGURABLE))
    a = p.parse_args(argv)
    if not a.url and not (a.check or a.setup is not None):
        raise MechanicError("INVALID_ARGS", detail="--url is required")
    if a.needs_login and a.backend not in ("auto", "browseros"):
        raise MechanicError("INVALID_ARGS", detail="--needs-login needs --backend auto or browseros")
    return a


def _slug(title, url):
    def clean(s):
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:64].strip("-")

    u = urlsplit(url)
    return clean(title or "") or clean(u.hostname + u.path)


def _find(ingest, url):
    """Path of the existing output for this source, else None."""
    for name in sorted(os.listdir(ingest)):
        if not name.endswith(".md"):
            continue
        try:
            with open(os.path.join(ingest, name), encoding="utf-8") as f:
                if frontmatter.parse(f.read())[0].get("source") == url:
                    return os.path.join(ingest, name)
        except (OSError, UnicodeDecodeError):
            continue


def _free(ingest, slug):
    n = 1
    while True:
        base = slug if n == 1 else f"{slug[: 64 - len(str(n)) - 1].strip('-')}-{n}"
        path = os.path.join(ingest, f"{base}.md")
        if not os.path.exists(path):
            return path
        n += 1


def _code(e):
    return "NO_CONTENT" if e.code == "NO_CONTENT" else "auth-required" if e.code == "auth" else e.code


def _fetch(url, flags, env, root):
    """Walk the selector until a backend returns (backend, (title, markdown)); else re-raise the last failure."""
    prior, last = None, None
    while (backend := select_backend(url, flags, prior)) is not None:
        try:
            ensure(backend, env, root)
            return backend, ADAPTERS[backend](url, env)
        except MechanicError as e:
            last, prior = e, {"backend": backend, "code": _code(e)}
        except OSError as e:  # a stray I/O failure inside an adapter is a provider error, never a traceback
            last, prior = ConnectorError("provider", reason=str(e)[:200]), {"backend": backend, "code": "provider"}
    raise last


def _admin(a, env):
    """--setup[=backend] then --check: JSON `backends` = {backend: {configured, version, missing[]}}; setup writes only preferences.md."""
    root = vault_io.vault_root(env)
    written = []
    if a.setup is not None:
        target = a.setup or (a.backend if a.backend != "auto" else "agent-browser")
        _, written = setup.setup(target, env, root)
    names = (a.backend,) if a.backend != "auto" else CHECKED
    return written, [], {"backends": setup.check(env, root, names)}


def _run(argv, env):
    a = _parse(argv)
    if a.check or a.setup is not None:
        return _admin(a, env)
    validate_url(a.url)
    root = vault_io.vault_root(env)
    ingest = os.path.join(root, OUT)
    if not os.path.isdir(ingest):
        raise MechanicError("PATH_NOT_FOUND", path=OUT)
    existing = _find(ingest, a.url)
    if existing and not a.force:
        result.log("skipped (idempotent)")
        return [], [f"{OUT}/{os.path.basename(existing)}"]
    backend, (title, body) = _fetch(a.url, {"backend": a.backend, "needs_login": a.needs_login}, env, root)
    slug = _slug(title, a.url)
    validate.slug(slug)
    path = existing or _free(ingest, slug)
    today = datetime.date.today().isoformat()
    created = today
    if existing:
        with open(existing, encoding="utf-8") as f:
            created = frontmatter.parse(f.read())[0].get("created", today)
    fm = {"type": TYPE, "topics": [], "source": a.url, "title": title or slug, "created": created, "updated": today, "fetched-by": backend}
    try:
        atomic_write(path, frontmatter.dump(fm, body))
    except OSError as e:
        result.log(f"write failed ({e})")
        raise MechanicError("WRITE_FAILED", error=str(e))
    return [f"{OUT}/{os.path.basename(path)}"], []


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
