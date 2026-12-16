import contextlib
import datetime
import fnmatch
import hashlib
import json
import os
import re
import secrets as _rand
import shutil
import sys

from .connector import ConnectorError
from .result import MechanicError

LOCK_NAME = ".gilberto-backup.lock"
VERSION = 1
SNAPSHOT_FMT = "%Y%m%dT%H%M%SZ"
STAGING = ".gilberto-restore-staging-"
PRE_RESTORE = "_pre-restore"
EXCLUDED_DIRS = {".git": "repository internals", ".cache": "cache", "_cache": "cache", "node_modules": "cache", PRE_RESTORE: "pre-restore copies"}
EXCLUDED_FILES = {".DS_Store": "cache", "Thumbs.db": "cache", LOCK_NAME: "backup lock"}
SENSITIVE_DIRS = {"_secrets"}
SENSITIVE_FILES = (".env", "*.env", "*.pem", "*.key")
_SHA = re.compile(r"[0-9a-f]{64}")
_DRIVE = re.compile(r"[A-Za-z]:")


def safe_rel(path):
    """Relative POSIX path with no empty, `.` or `..` segment, drive, backslash or NUL; else UNSAFE_PATH."""
    ok = (
        isinstance(path, str)
        and path
        and "\x00" not in path
        and "\\" not in path
        and not path.startswith("/")
        and not _DRIVE.match(path)
        and all(p not in ("", ".", "..") for p in path.split("/"))
    )
    if not ok:
        raise MechanicError("UNSAFE_PATH", input=path if isinstance(path, str) else None)
    return path


def sha256(data):
    return hashlib.sha256(data).hexdigest()


_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _no_links(base, parts):
    """Join `parts` under `base`; UNSAFE_PATH when an existing component is a symlink (never followed)."""
    cur = base
    for p in parts:
        cur = os.path.join(cur, p)
        if os.path.islink(cur):
            raise MechanicError("UNSAFE_PATH", input="/".join(parts), reason="symlink")
    return cur


class LocalTransport:
    """Transport contract `put|get|exists|list` over a local or sync-synced folder; symlinks are never followed."""

    def __init__(self, base):
        self.base = base

    def _path(self, key):
        return _no_links(self.base, safe_rel(key).split("/"))

    def put(self, key, data):
        path = self._path(key)
        tmp = f"{path}.tmp.{os.getpid()}.{_rand.token_hex(4)}"
        try:
            cur = self.base
            os.makedirs(cur, exist_ok=True)
            for p in key.split("/")[:-1]:
                cur = os.path.join(cur, p)
                os.makedirs(cur, exist_ok=True)
                if os.path.islink(cur):
                    raise MechanicError("UNSAFE_PATH", input=key, reason="symlink")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except OSError as e:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise ConnectorError("provider", reason=f"write failed: {e.strerror}") from e
        except MechanicError:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    def get(self, key):
        try:
            fd = os.open(self._path(key), os.O_RDONLY | _NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                return f.read()
        except FileNotFoundError:
            raise ConnectorError("not-found", key=key)
        except OSError as e:
            raise ConnectorError("provider", reason=f"read failed: {e.strerror}") from e

    def exists(self, key):
        p = self._path(key)
        return os.path.isfile(p) and not os.path.islink(p)

    def list(self, prefix):
        top = self._path(prefix.rstrip("/"))
        keys = []
        for d, dirs, files in os.walk(top):
            dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
            for name in files:
                full = os.path.join(d, name)
                if ".tmp." not in name and not os.path.islink(full):
                    keys.append("/".join(os.path.relpath(full, self.base).split(os.sep)))
        return sorted(keys)


def _sensitive(name):
    return any(fnmatch.fnmatch(name, p) for p in SENSITIVE_FILES)


def walk_vault(root, include_sensitive=False):
    """-> (files, excluded). Files are vault-relative POSIX paths; symlinks are never followed."""
    files, excluded = [], []
    for d, dirs, names in os.walk(root):
        rel_d = "" if d == root else os.path.relpath(d, root).replace(os.sep, "/")
        join = lambda n: f"{rel_d}/{n}" if rel_d else n
        keep = []
        for n in sorted(dirs):
            if os.path.islink(os.path.join(d, n)):
                excluded.append({"path": join(n), "reason": "symlink"})
            elif n in EXCLUDED_DIRS:
                excluded.append({"path": join(n), "reason": EXCLUDED_DIRS[n]})
            elif n.startswith(STAGING):
                excluded.append({"path": join(n), "reason": "restore staging"})
            else:
                keep.append(n)
        dirs[:] = keep
        for n in sorted(names):
            p = join(n)
            if os.path.islink(os.path.join(d, n)):
                excluded.append({"path": p, "reason": "symlink"})
            elif n in EXCLUDED_FILES:
                excluded.append({"path": p, "reason": EXCLUDED_FILES[n]})
            elif (_sensitive(n) or SENSITIVE_DIRS.intersection(p.split("/")[:-1])) and not include_sensitive:
                excluded.append({"path": p, "reason": "sensitive"})
            else:
                files.append(p)
    return files, excluded


_LOCK_AT = 1 << 20  # Windows byte-range lock lives past the pid text so readers are never blocked


def _flock(fd):
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, _LOCK_AT, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        os.lseek(fd, 0, os.SEEK_SET)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _funlock(fd):
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, _LOCK_AT, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def lock(root):
    """Exclusive non-overlap lock: an OS lock on `.gilberto-backup.lock`, released by the kernel when the holder exits or crashes
    (no stale state, no pid probing). The file stays in place so there is no create/unlink race."""
    path = os.path.join(root, LOCK_NAME)
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as e:
        raise MechanicError("BACKUP_READ_FAILED", path=LOCK_NAME, reason=e.strerror) from e
    try:
        _flock(fd)
    except OSError:
        try:
            pid = int(os.pread(fd, 32, 0).decode().strip() or 0) or None
        except (OSError, ValueError):
            pid = None
        os.close(fd)
        raise MechanicError("BACKUP_LOCKED", pid=pid) from None
    try:
        os.ftruncate(fd, 0)
        os.pwrite(fd, str(os.getpid()).encode(), 0)
        yield
    finally:
        with contextlib.suppress(OSError):
            _funlock(fd)
        os.close(fd)


def _name(now, taken):
    t = datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") if now else datetime.datetime.now(datetime.timezone.utc)
    base = t.strftime(SNAPSHOT_FMT)
    name, i = base, 0
    while name in taken:
        i += 1
        name = f"{base}-{i}"
    return name


def _read_file(root, rel):
    try:
        with open(os.path.join(root, *rel.split("/")), "rb") as f:
            return f.read()
    except OSError as e:
        raise MechanicError("BACKUP_READ_FAILED", path=rel, reason=e.strerror) from e


def _intact(transport, key, digest):
    """True iff the stored object exists and its bytes match its address; a damaged one is never trusted."""
    try:
        return sha256(transport.get(key)) == digest
    except ConnectorError as e:
        if e.code == "not-found":
            return False
        raise


def run(root, transport, vault_id, now=None, include_sensitive=False):
    """Incremental backup: upload objects not yet present, write the snapshot manifest last."""
    with lock(root):
        files, excluded = walk_vault(root, include_sensitive)
        entries, seen, uploaded, reused, repaired = [], set(), 0, 0, 0
        for rel in files:
            data = _read_file(root, rel)
            digest = sha256(data)
            entries.append({"path": rel, "size": len(data), "sha256": digest})
            if digest in seen:
                continue
            seen.add(digest)
            key = f"{vault_id}/objects/{digest}"
            if _intact(transport, key, digest):
                reused += 1
                continue
            damaged = transport.exists(key)
            transport.put(key, data)
            if damaged:
                if not _intact(transport, key, digest):
                    raise MechanicError("HASH_MISMATCH", sha256=digest)
                repaired += 1
            else:
                uploaded += 1
        reused += len(entries) - len(seen)
        name = _name(now, {s["name"] for s in list_snapshots(transport, vault_id)})
        created = (now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        manifest = {"version": VERSION, "vault_id": vault_id, "created": created, "files": entries, "excluded": excluded}
        transport.put(f"{vault_id}/snapshots/{name}.json", json.dumps(manifest, indent=1).encode())
        return {"snapshot": name, "uploaded": uploaded, "reused": reused, "repaired": repaired, "files": len(entries), "excluded": excluded, "sensitive_excluded": [e["path"] for e in excluded if e["reason"] == "sensitive"]}


def list_snapshots(transport, vault_id):
    prefix = f"{vault_id}/snapshots/"
    return [{"name": k[len(prefix):-len(".json")]} for k in transport.list(prefix) if k.endswith(".json")]


def latest(transport, vault_id):
    names = [s["name"] for s in list_snapshots(transport, vault_id)]
    return max(names) if names else None


def read_snapshot(transport, vault_id, name):
    """-> validated manifest; INVALID_SNAPSHOT on malformed, UNSAFE_PATH on a path escaping the vault."""
    bad = lambda reason: MechanicError("INVALID_SNAPSHOT", snapshot=name, reason=reason)
    try:
        m = json.loads(transport.get(f"{vault_id}/snapshots/{safe_rel(name)}.json"))
    except ValueError:
        raise bad("not json")
    if not isinstance(m, dict) or m.get("version") != VERSION or not isinstance(m.get("files"), list):
        raise bad("unsupported or malformed manifest")
    m.setdefault("excluded", [])
    for f in m["files"]:
        if not isinstance(f, dict) or not isinstance(f.get("size"), int) or not _SHA.fullmatch(str(f.get("sha256"))):
            raise bad("malformed file entry")
        safe_rel(f.get("path"))
    return m


def fetch_verified(transport, vault_id, digest):
    """-> object bytes; HASH_MISMATCH when content does not match its address."""
    data = transport.get(f"{vault_id}/objects/{digest}")
    if sha256(data) != digest:
        raise MechanicError("HASH_MISMATCH", sha256=digest)
    return data
