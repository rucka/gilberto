import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import bundle, secrets, vault_io  # noqa: E402
from _lib.result import ArgParser, MechanicError  # noqa: E402


def _args(argv):
    p = ArgParser(prog="utility-secrets-export", allow_abbrev=False, add_help=False)
    p.add_argument("--out", required=True)
    p.add_argument("--force", action="store_true")
    return bundle.parse(p, argv)


def _write(path, data):
    """Atomic write, mode 600 from creation (also when replacing an existing file)."""
    tmp = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.tmp.{os.getpid()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as e:
        raise MechanicError("OUT_UNWRITABLE", path=path, reason=e.strerror)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError as e:
        os.unlink(tmp)
        raise MechanicError("OUT_UNWRITABLE", path=path, reason=e.strerror)


def _inside(path, root):
    """True when path is root or below it, by filesystem identity (case-insensitive / normalising volumes), not by text."""
    p = path
    while True:
        if os.path.lexists(p) and os.path.samefile(p, root):
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def _run(argv, env):
    a = _args(argv)
    root = vault_io.vault_root(env)
    out = os.path.realpath(a.out)
    if _inside(out, root):
        raise MechanicError("VAULT_PATH_REFUSED", path=out, reason="the vault is cloud-synced: write the bundle outside it")
    if os.path.isdir(out):
        raise MechanicError("OUT_UNWRITABLE", path=out, reason="is a directory")
    if os.path.lexists(a.out) and not a.force:
        raise MechanicError("OUT_EXISTS", path=out, fix="re-run with --force to overwrite")
    pairs = secrets.list(root)
    if not pairs:
        raise MechanicError("NO_SECRETS", reason="no stored secret found (keychain profiles need anatomy/integrations/<provider>/<profile>.md)")
    entries = [{"provider": p, "profile": pr, "value": secrets.get(p, pr)} for p, pr in pairs]
    _write(out, bundle.encrypt(entries, bundle.read_passphrase(env, confirm=True)))
    return {"status": "ok", "out": out, "count": len(pairs), "entries": [f"{p}:{pr}" for p, pr in pairs]}


def main(argv=None, env=None):
    return bundle.cli(_run, argv, env)


if __name__ == "__main__":
    sys.exit(main())
