import contextlib
import datetime
import fnmatch
import hashlib
import json
import os
import re
import sys

from .connector import ConnectorError
from .result import MechanicError

LOCK_NAME = ".gilberto-backup.lock"
VERSION = 1
SNAPSHOT_FMT = "%Y%m%dT%H%M%SZ"
EXCLUDED_DIRS = {".git": "repository internals", ".cache": "cache", "_cache": "cache", "node_modules": "cache", "_pre-restore": "pre-restore copies"}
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


class LocalTransport:
    """Transport contract `put|get|exists|list` over a local or sync-synced folder."""

    def __init__(self, base):
        self.base = base

    def _path(self, key):
        return os.path.join(self.base, *safe_rel(key).split("/"))

    def put(self, key, data):
        path = self._path(key)
        tmp = f"{path}.tmp.{os.getpid()}"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except OSError as e:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise ConnectorError("provider", reason=f"write failed: {e.strerror}") from e

    def get(self, key):
        try:
            with open(self._path(key), "rb") as f:
                return f.read()
        except FileNotFoundError:
            raise ConnectorError("not-found", key=key)
        except OSError as e:
            raise ConnectorError("provider", reason=f"read failed: {e.strerror}") from e

    def exists(self, key):
        return os.path.isfile(self._path(key))

    def list(self, prefix):
        top = self._path(prefix.rstrip("/"))
        keys = []
        for d, _, files in os.walk(top):
            for name in files:
                if ".tmp." not in name:
                    keys.append("/".join(os.path.relpath(os.path.join(d, name), self.base).split(os.sep)))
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


def _pid_alive(pid):
    if sys.platform == "win32":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


@contextlib.contextmanager
def lock(root):
    """Exclusive non-overlap lock in the vault root; a lock left by a dead process is reclaimed (posix)."""
    path = os.path.join(root, LOCK_NAME)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                with open(path) as f:
                    pid = int(f.read().strip())
            except (OSError, ValueError):
                pid = None
            if pid is not None and _pid_alive(pid):
                raise MechanicError("BACKUP_LOCKED", pid=pid)
            with contextlib.suppress(OSError):
                os.unlink(path)
    else:
        raise MechanicError("BACKUP_LOCKED")
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)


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


def run(root, transport, vault_id, now=None, include_sensitive=False):
    """Incremental backup: upload objects not yet present, write the snapshot manifest last."""
    with lock(root):
        files, excluded = walk_vault(root, include_sensitive)
        entries, seen, uploaded, reused = [], set(), 0, 0
        for rel in files:
            data = _read_file(root, rel)
            digest = sha256(data)
            entries.append({"path": rel, "size": len(data), "sha256": digest})
            if digest in seen:
                continue
            seen.add(digest)
            key = f"{vault_id}/objects/{digest}"
            if transport.exists(key):
                reused += 1
            else:
                transport.put(key, data)
                uploaded += 1
        reused += len(entries) - len(seen)
        name = _name(now, {s["name"] for s in list_snapshots(transport, vault_id)})
        created = (now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        manifest = {"version": VERSION, "vault_id": vault_id, "created": created, "files": entries, "excluded": excluded}
        transport.put(f"{vault_id}/snapshots/{name}.json", json.dumps(manifest, indent=1).encode())
        return {"snapshot": name, "uploaded": uploaded, "reused": reused, "files": len(entries), "excluded": excluded, "sensitive_excluded": [e["path"] for e in excluded if e["reason"] == "sensitive"]}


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
