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
VERIFY_DAYS = 7  # an object verified within this window is trusted on existence alone
STATE_NAME = ".gilberto-backup-state.json"
EXCLUDED_FILES = {".DS_Store": "cache", "Thumbs.db": "cache", LOCK_NAME: "backup lock", STATE_NAME: "backup state"}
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


def _norm(name):
    return name.rstrip(" .").casefold()


_R_DIRS = {_norm(d) for d in EXCLUDED_DIRS}
_R_FILES = {_norm(f) for f in EXCLUDED_FILES}
_R_STAGING = _norm(STAGING)
_R_SHORT = re.compile(r"(?:%s)~\d+(?:\..*)?" % "|".join(re.escape(re.sub(r"[. ]", "", n)[:6]) for n in _R_DIRS | _R_FILES | {_R_STAGING}))


def _reserved(path):
    """True for a path the backup itself never stores: excluded dirs/files, staging dirs, lock and state. Case/trailing dot-space insensitive, ignores NTFS `:stream` suffixes and refuses 8.3 short names (Windows/NTFS aliases)."""
    parts = [_norm(p.split(":", 1)[0]) for p in path.split("/")]  # NTFS stream suffix (`.git::$INDEX_ALLOCATION`) aliases its base name
    if any(_R_SHORT.fullmatch(p) for p in parts):  # 8.3 short names (`GIT~1`)
        return True
    return any(d in _R_DIRS or d.startswith(_R_STAGING) for d in parts[:-1]) or parts[-1] in _R_DIRS or parts[-1] in _R_FILES or parts[-1].startswith(_R_STAGING)


DEFAULT_FOLDER = "gilberto-backup"
_FOLDER = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def folder_name(folder):
    """Provider folder (one path segment) that holds a destination's backups; default `gilberto-backup`."""
    if folder is None:
        return DEFAULT_FOLDER
    if not isinstance(folder, str) or not _FOLDER.fullmatch(folder):
        raise ConnectorError("provider", reason="backup folder must be a lowercase slug")
    return folder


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


def _real_base(base):
    """Absolute base; UNSAFE_PATH when the base or any existing ancestor is a symlink (configure the real folder)."""
    base = os.path.abspath(base)
    cur = os.path.splitdrive(base)[0] + os.sep
    for p in os.path.relpath(base, cur).split(os.sep):
        cur = os.path.join(cur, p)
        if os.path.islink(cur):
            raise MechanicError("UNSAFE_PATH", input=base, reason="symlinked destination; use the real folder")
    return base


class LocalTransport:
    """Transport contract `put|get|exists|list` over a local or sync-synced folder; symlinks are never followed."""

    def __init__(self, base):
        self.base = base

    def _path(self, key):
        return _no_links(_real_base(self.base), safe_rel(key).split("/"))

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
        top = self._path(prefix.rstrip("/")) if prefix.rstrip("/") else _real_base(self.base)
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
            elif _reserved(join(n)):
                excluded.append({"path": join(n), "reason": "reserved path"})
            else:
                keep.append(n)
        dirs[:] = keep
        for n in sorted(names):
            p = join(n)
            if os.path.islink(os.path.join(d, n)):
                excluded.append({"path": p, "reason": "symlink"})
            elif n in EXCLUDED_FILES:
                excluded.append({"path": p, "reason": EXCLUDED_FILES[n]})
            elif _reserved(p):
                excluded.append({"path": p, "reason": "reserved path"})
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
            os.lseek(fd, 0, os.SEEK_SET)
            pid = int(os.read(fd, 32).decode().strip() or 0) or None
        except (OSError, ValueError):
            pid = None
        os.close(fd)
        raise MechanicError("BACKUP_LOCKED", pid=pid) from None
    try:
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, str(os.getpid()).encode())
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


def _intact(transport, key, digest, data=None):
    """True iff the stored object exists and its bytes match its address; a damaged one is never trusted."""
    try:
        if data is not None and callable(getattr(transport, "matches", None)):
            matched = transport.matches(key, data, digest)
            if matched is not None:
                return matched
        return sha256(transport.get(key)) == digest
    except ConnectorError as e:
        if e.code == "not-found":
            return False
        raise


def _day(now):
    t = datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") if now else datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%d")


def _fresh(verified, digest, today):
    try:
        age = datetime.date.fromisoformat(today) - datetime.date.fromisoformat(verified[digest])
    except (KeyError, ValueError, TypeError):
        return False
    return 0 <= age.days < VERIFY_DAYS


def run(root, transport, vault_id, now=None, include_sensitive=False, verified=None):
    """Incremental backup: upload objects not yet present, write the snapshot manifest last.
    `verified` records the date of the last integrity check; existing objects are always rechecked;
    without it every object is downloaded and hashed."""
    today = _day(now)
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
            if _intact(transport, key, digest, data):
                reused += 1
                if verified is not None:
                    verified[digest] = today
                continue
            damaged = transport.exists(key)
            transport.put(key, data)
            if damaged:
                if not _intact(transport, key, digest, data):
                    raise MechanicError("HASH_MISMATCH", sha256=digest)
                repaired += 1
            else:
                uploaded += 1
            if verified is not None:
                verified[digest] = today
        reused += len(entries) - len(seen)
        name = _name(now, {s["name"] for s in list_snapshots(transport, vault_id)})
        created = (now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        manifest = {"version": VERSION, "vault_id": vault_id, "created": created, "files": entries, "excluded": excluded}
        transport.put(f"{vault_id}/snapshots/{name}.json", json.dumps(manifest, indent=1).encode())
        return {"snapshot": name, "uploaded": uploaded, "reused": reused, "repaired": repaired, "files": len(entries), "excluded": excluded, "sensitive_excluded": [e["path"] for e in excluded if e["reason"] == "sensitive"]}


def list_snapshots(transport, vault_id):
    prefix = f"{vault_id}/snapshots/"
    return [{"name": k[len(prefix):-len(".json")]} for k in transport.list(prefix) if k.endswith(".json")]


def vault_ids(transport):
    """Vault ids that have at least one snapshot at the destination (for restore on a machine with no config)."""
    ids = {k.split("/")[0] for k in transport.list("") if k.endswith(".json") and k.split("/")[1:2] == ["snapshots"]}
    return sorted(ids)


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
        if not isinstance(f, dict) or type(f.get("size")) is not int or f["size"] < 0 or not _SHA.fullmatch(str(f.get("sha256"))):
            raise bad("malformed file entry")
        if _reserved(safe_rel(f.get("path"))):
            raise MechanicError("UNSAFE_PATH", input=f["path"], reason="reserved path")
    return m


def fetch_verified(transport, vault_id, digest):
    """-> object bytes; HASH_MISMATCH when content does not match its address."""
    data = transport.get(f"{vault_id}/objects/{digest}")
    if sha256(data) != digest:
        raise MechanicError("HASH_MISMATCH", sha256=digest)
    return data


def is_vault(path):
    return os.path.isfile(os.path.join(path, "anatomy", "anatomy.md"))


def _dest(target, rel):
    """Absolute path of a manifest entry inside target; UNSAFE_PATH when any existing component is a symlink."""
    return _no_links(target, safe_rel(rel).split("/"))


def check_target(target):
    """Restore target must be a vault, or empty/absent; anything else is refused."""
    if os.path.islink(target) or (os.path.exists(target) and not os.path.isdir(target)):
        raise MechanicError("RESTORE_TARGET_REFUSED", reason="target is not a plain directory")
    if os.path.isdir(target) and not is_vault(target) and [n for n in os.listdir(target) if n != LOCK_NAME]:
        raise MechanicError("RESTORE_TARGET_REFUSED", reason="target is not a vault and not empty")


def plan_restore(transport, vault_id, name, target):
    """Read-only preview: files that would be new, overwritten or unchanged, plus local-only files that are kept."""
    check_target(target)
    m = read_snapshot(transport, vault_id, name)
    paths = [f["path"] for f in m["files"]]
    if len(set(paths)) != len(paths):
        raise MechanicError("INVALID_SNAPSHOT", snapshot=name, reason="duplicate path")
    new, overwrite, unchanged = [], [], []
    for f in m["files"]:
        dest = _dest(target, f["path"])
        if not os.path.lexists(dest):
            new.append(f)
        elif not os.path.isfile(dest):
            raise MechanicError("UNSAFE_PATH", input=f["path"], reason="not a regular file")
        else:
            with open(dest, "rb") as fh:
                same = sha256(fh.read()) == f["sha256"]
            (unchanged if same else overwrite).append(f)
    local = walk_vault(target, include_sensitive=True)[0] if os.path.isdir(target) else []
    keep = sorted(set(local) - set(paths))
    return {
        "snapshot": name, "created": m.get("created"), "new": new, "overwrite": overwrite, "unchanged": unchanged,
        "local_only": keep, "excluded": m["excluded"],
    }


def _stage(transport, vault_id, items, stage):
    """Download and hash-verify every object into `stage`; any mismatch aborts before the target is touched."""
    done = {}
    for f in items:
        out = os.path.join(stage, *f["path"].split("/"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if f["sha256"] in done:
            if os.path.getsize(done[f["sha256"]]) != f["size"]:
                raise MechanicError("HASH_MISMATCH", path=f["path"], reason="size differs from manifest")
            shutil.copyfile(done[f["sha256"]], out)
            continue
        data = fetch_verified(transport, vault_id, f["sha256"])
        if len(data) != f["size"]:
            raise MechanicError("HASH_MISMATCH", path=f["path"], reason="size differs from manifest")
        with open(out, "wb") as fh:
            fh.write(data)
        done[f["sha256"]] = out


def _mkdirs(base, parts, made):
    """Create `parts` under `base` one level at a time, refusing a symlink before any write; new dirs are appended to `made`."""
    cur = base
    for p in parts:
        cur = os.path.join(cur, p)
        if os.path.islink(cur):
            raise MechanicError("UNSAFE_PATH", input="/".join(parts), reason="symlink")
        if not os.path.isdir(cur):
            os.mkdir(cur)
            made.append(cur)


def _aside_dir(target, ts):
    """Fresh `_pre-restore/<ts>[-n]` (never reuses an earlier copy, never through a symlink) -> relative name."""
    _mkdirs(target, [PRE_RESTORE], [])
    name, i = ts, 0
    while os.path.lexists(os.path.join(target, PRE_RESTORE, name)):
        i += 1
        name = f"{ts}-{i}"
    os.mkdir(os.path.join(target, PRE_RESTORE, name))
    return f"{PRE_RESTORE}/{name}"


def _rollback(done, made):
    """Undo an interrupted apply: overwritten files get their prior bytes back, new files and the dirs made for them go away."""
    for dest, saved in reversed(done):
        with contextlib.suppress(OSError):
            if saved:
                shutil.copy2(saved, dest)
            else:
                os.unlink(dest)
    for d in reversed(made):
        with contextlib.suppress(OSError):
            os.rmdir(d)


def apply_restore(transport, vault_id, name, target, now=None):
    """Stage + verify everything, copy overwritten files to `_pre-restore/<ts>/`, then apply atomically as a whole: any failure
    rolls the vault back to its prior state. Never deletes; local-only files stay."""
    check_target(target)
    made = []
    if not os.path.isdir(target):
        parent = os.path.dirname(os.path.abspath(target))
        os.makedirs(parent, exist_ok=True)
        os.mkdir(target)
        made.append(target)
    ts = (datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") if now else datetime.datetime.now(datetime.timezone.utc)).strftime(SNAPSHOT_FMT)
    done, aside_rel = [], None
    try:
        with lock(target):
            plan = plan_restore(transport, vault_id, name, target)
            stage = os.path.join(target, f"{STAGING}{ts}-{_rand.token_hex(3)}")
            incoming = plan["new"] + plan["overwrite"]
            try:
                _stage(transport, vault_id, incoming, stage)
                if plan["overwrite"]:
                    aside_rel = _aside_dir(target, ts)
                    aside = os.path.join(target, *aside_rel.split("/"))
                    for f in plan["overwrite"]:
                        parts = f["path"].split("/")
                        _mkdirs(aside, parts[:-1], [])
                        shutil.copy2(_dest(target, f["path"]), os.path.join(aside, *parts))
                overwritten = {f["path"] for f in plan["overwrite"]}
                for f in incoming:
                    parts = f["path"].split("/")
                    _mkdirs(target, parts[:-1], made)
                    dest = _dest(target, f["path"])
                    saved = os.path.join(aside, *parts) if f["path"] in overwritten else None
                    done.append((dest, saved))
                    os.replace(os.path.join(stage, *parts), dest)
            except BaseException as e:
                _rollback(done, made)
                if isinstance(e, OSError):
                    raise MechanicError("RESTORE_FAILED", reason=e.strerror, pre_restore=aside_rel) from e
                raise
            finally:
                shutil.rmtree(stage, ignore_errors=True)
    except BaseException:
        for d in reversed(made):
            with contextlib.suppress(OSError):
                os.rmdir(d)
        raise
    return {
        "snapshot": name, "restored": [f["path"] for f in plan["new"]], "overwritten": [f["path"] for f in plan["overwrite"]],
        "unchanged": [f["path"] for f in plan["unchanged"]], "local_only": plan["local_only"], "excluded": plan["excluded"],
        "pre_restore": aside_rel,
    }
