import datetime
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import result, scopes, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

RESERVED = validate.PILLARS + scopes.PILLARS + ("anatomy", "scopes")
ACCOUNT = re.compile(r"[^\s|,\\][^|,\\\n]*")


def _parse(argv):
    p = result.ArgParser(prog="mechanic-forge-scope")
    p.add_argument("--slug", required=True)
    p.add_argument("--layout", required=True)
    p.add_argument("--private", action="store_true")
    p.add_argument("--storage", default="reference")
    p.add_argument("--accounts", default="")
    return p.parse_args(argv)


def _run(argv, env):
    a = _parse(argv)
    root = vault_io.vault_root(env)
    validate.slug(a.slug)
    if a.slug in RESERVED:
        raise MechanicError("RESERVED_NAME", input=a.slug)
    if a.layout not in scopes.LAYOUTS:
        raise MechanicError("INVALID_LAYOUT", input=a.layout, allowed=list(scopes.LAYOUTS))
    if a.storage not in scopes.STORAGE:
        raise MechanicError("INVALID_STORAGE", input=a.storage, allowed=list(scopes.STORAGE))
    accounts = list(dict.fromkeys(s.strip() for s in a.accounts.split(",") if s.strip()))
    for acc in accounts:
        if not ACCOUNT.fullmatch(acc):
            raise MechanicError("INVALID_ACCOUNTS", input=acc)
    text = scopes.read(root)
    if not text:
        raise MechanicError("REGISTRY_NOT_FOUND", file=scopes.REGISTRY)
    if any(r["scope"] == a.slug for r in scopes.parse(text)):
        raise MechanicError("SCOPE_EXISTS", input=a.slug)
    path = vault_io.resolve(root, scopes.REGISTRY)
    today = datetime.date.today().isoformat()

    written = []
    try:
        with Transaction() as t:
            if a.layout == "folder":
                written += scopes.scaffold(t, root, a.slug, today)
            line = scopes.row(a.slug, a.layout, a.private, a.storage, accounts)
            t.write(path, scopes.append_row(text, line))
            written.append(scopes.REGISTRY)
    except OSError as e:
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    return written, []


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
