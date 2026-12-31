import contextlib
import datetime
import errno
import fnmatch
import hashlib
import hmac
import stat
import json
import os
import re
import secrets as _rand
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from . import backup_pack
from .connector import ConnectorError
from .result import MechanicError

LOCK_NAME = ".gilberto-backup.lock"
VERSION = 1
SNAPSHOT_FMT = "%Y%m%dT%H%M%SZ"
STAGING = ".gilberto-restore-staging-"
PRE_RESTORE = "_pre-restore"
EXCLUDED_DIRS = {".git": "repository internals", ".cache": "cache", "_cache": "cache", "node_modules": "cache", PRE_RESTORE: "pre-restore copies"}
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

    verification_scope = "local"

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
    def failed(error):
        raise MechanicError("BACKUP_READ_FAILED", reason=error.strerror) from error

    files, excluded = [], []
    for d, dirs, names in os.walk(root, onerror=failed):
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
        fd = os.open(path, os.O_RDWR | os.O_CREAT | _NOFOLLOW, 0o600)
    except OSError as e:
        raise MechanicError("BACKUP_READ_FAILED", path=LOCK_NAME, reason=e.strerror) from e
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        raise MechanicError("UNSAFE_PATH", input=LOCK_NAME, reason="invalid lock file")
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


@contextlib.contextmanager
def _source_file(root, rel):
    try:
        with _secure_open(os.path.join(os.path.realpath(root), *safe_rel(rel).split("/"))) as handle:
            yield handle
    except FileNotFoundError as e:
        raise MechanicError("BACKUP_SOURCE_CHANGED", reason="file disappeared during backup") from e
    except OSError as e:
        raise MechanicError("BACKUP_READ_FAILED", reason=e.strerror) from e



def _read_file(root, rel):
    with _source_file(root, rel) as handle:
        return handle.read()


def _inventory(root, include_sensitive):
    files, excluded = walk_vault(root, include_sensitive)
    entries = []
    for rel in files:
        digest, size = hashlib.sha256(), 0
        with _source_file(root, rel) as handle:
            while data := handle.read(1024 * 1024):
                size += len(data)
                digest.update(data)
        entries.append({"path": rel, "size": size, "sha256": digest.hexdigest()})
    return entries, excluded


def _baseline_path(root, path):
    path = _real_base(path)
    try:
        if any(parent.samefile(root) for parent in Path(path).parents):
            raise MechanicError("BACKUP_BASELINE_INVALID", reason="baseline must be outside vault")
    except OSError as e:
        raise MechanicError("BACKUP_BASELINE_IO", reason=e.strerror) from e
    if os.path.lexists(path):
        raise MechanicError("BACKUP_BASELINE_INVALID", reason="baseline already exists")
    return path


def _write_baseline(path, record):
    directory = None
    try:
        if os.name != "nt":
            directory = _secure_dir(os.path.dirname(path))
            path = os.path.basename(path)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | _NOFOLLOW, 0o600, dir_fd=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f)
            f.flush()
            os.fsync(f.fileno())
        if directory is not None:
            os.fsync(directory)
    except OSError as e:
        raise MechanicError("BACKUP_BASELINE_IO", reason=e.strerror) from e
    finally:
        if directory is not None:
            os.close(directory)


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


def _file_payloads(root, files, entries):
    seen = set()
    for rel in files:
        data = _read_file(root, rel)
        digest = sha256(data)
        entries.append({"path": rel, "size": len(data), "sha256": digest})
        if digest not in seen:
            seen.add(digest)
            yield digest, data



def _packed_payloads(root, entries, packs, chunks):
    # Schedule large files first so their chunks can use the whole transfer window.
    seen = set()
    for address, data in backup_pack.segments(entries, lambda rel: _source_file(root, rel), sha256, chunks):
        if address not in seen:
            seen.add(address)
            yield address, data
    for data, members in backup_pack.payloads(entries, lambda rel: _read_file(root, rel), sha256):
        digest = sha256(data)
        if digest in packs or digest in seen:
            raise MechanicError("INVALID_SNAPSHOT", reason="ambiguous pack address")
        packs[digest] = members
        yield digest, data



@contextlib.contextmanager
def _temporary_payloads(error_code):
    try:
        handle = tempfile.TemporaryFile()
    except OSError as error:
        raise MechanicError(error_code, reason=error.strerror) from error
    try:
        yield handle
    except BaseException:
        with contextlib.suppress(OSError):
            handle.close()
        raise
    else:
        try:
            handle.close()
        except OSError as error:
            raise MechanicError(error_code, reason=error.strerror) from error


def _spool_payloads(spool, payloads):
    sizes = []
    for digest, data in payloads:
        spool.write(data)
        sizes.append((digest, len(data)))
    spool.seek(0)
    def replay():
        for digest, size in sizes:
            try:
                data = spool.read(size)
            except OSError as error:
                raise MechanicError("BACKUP_PREPARE_IO", reason=error.strerror) from error
            if len(data) != size or sha256(data) != digest:
                raise MechanicError("BACKUP_PREPARE_IO", reason="temporary data failed verification")
            yield digest, data

    return replay()


def _store_object(transport, vault_id, item):
    digest, data = item
    key = f"{vault_id}/objects/{digest}"
    if _intact(transport, key, digest, data):
        return digest, "reused"
    damaged = transport.exists(key)
    transport.put(key, data)
    verify_write = getattr(transport, "verify_object_write", None)
    intact = verify_write(key, digest) if verify_write is not None else _intact(transport, key, digest, data)
    if not intact:
        raise MechanicError("HASH_MISMATCH", sha256=digest)
    return digest, "repaired" if damaged else "uploaded"


def run(root, transport, vault_id, now=None, include_sensitive=False, verified=None, baseline=None, *, packed=False):
    """Incremental backup with verified content-addressed writes and manifest publication last."""
    today = _day(now)
    with lock(root), contextlib.ExitStack() as resources:
        if baseline is not None:
            baseline = _baseline_path(root, baseline)
            inventory = _inventory(root, include_sensitive)
        packs, chunks = {}, {}
        if packed:
            entries, excluded = inventory if baseline is not None else _inventory(root, include_sensitive)
            try:
                spool = resources.enter_context(_temporary_payloads("BACKUP_PREPARE_IO"))
                payloads = _spool_payloads(spool, _packed_payloads(root, entries, packs, chunks))
            except OSError as error:
                raise MechanicError("BACKUP_PREPARE_IO", reason=error.strerror) from error
            if (entries, excluded) != _inventory(root, include_sensitive):
                raise MechanicError("BACKUP_SOURCE_CHANGED", reason="source changed during local capture")
        else:
            files, excluded = walk_vault(root, include_sensitive)
            entries = []
            payloads = _file_payloads(root, files, entries)
        counts = Counter()
        workers = getattr(transport, "backup_parallelism", 1) if packed else 1
        for digest, action in backup_pack.transfer(lambda item: _store_object(transport, vault_id, item), payloads, workers):
            counts[action] += 1
            if verified is not None:
                verified[digest] = today
        uploaded, reused, repaired = counts["uploaded"], counts["reused"], counts["repaired"]
        resources.close()
        if not packed:
            reused = len(entries) - uploaded - repaired
        name = _name(now, {s["name"] for s in list_snapshots(transport, vault_id)})
        created = (now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        manifest = {"version": VERSION, "vault_id": vault_id, "created": created, "files": entries, "excluded": excluded}
        if packed:
            manifest.update(version=backup_pack.VERSION, packs=packs, chunks=chunks)
        manifest_key = f"{vault_id}/snapshots/{name}.json"
        manifest_bytes = json.dumps(manifest, indent=1).encode()
        if baseline is not None:
            if not packed and (inventory != (entries, excluded) or inventory != _inventory(root, include_sensitive)):
                raise MechanicError("BACKUP_SOURCE_CHANGED", reason="source changed during backup")
            _write_baseline(baseline, {"version": VERSION, "vault_id": vault_id, "snapshot": name, "include_sensitive": include_sensitive,
                                       "manifest_sha256": sha256(manifest_bytes), "files": inventory[0]})
        transport.put(manifest_key, manifest_bytes)
        if transport.get(manifest_key) != manifest_bytes:
            raise MechanicError("HASH_MISMATCH", snapshot=name, reason="manifest readback differs")
        result = {"snapshot": name, "uploaded": uploaded, "reused": reused, "repaired": repaired,
                  "files": len(entries), "logical_bytes": sum(e["size"] for e in entries),
                  "excluded_by_reason": dict(Counter(e["reason"] for e in excluded))}
        if packed:
            result.update(format_version=backup_pack.VERSION, storage_objects=sum(counts.values()))
        if baseline is None:
            result.update(excluded=excluded, sensitive_excluded=[e["path"] for e in excluded if e["reason"] == "sensitive"])
        return result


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
    return _decode_snapshot(transport.get(f"{vault_id}/snapshots/{safe_rel(name)}.json"), name)


def _decode_snapshot(data, name):
    bad = lambda reason: MechanicError("INVALID_SNAPSHOT", snapshot=name, reason=reason)
    try:
        m = json.loads(data)
    except ValueError:
        raise bad("not json")
    if (not isinstance(m, dict) or type(m.get("version")) is not int
            or m["version"] not in (VERSION, backup_pack.VERSION) or not isinstance(m.get("files"), list)):
        raise bad("unsupported or malformed manifest")
    m.setdefault("excluded", [])
    paths = set()
    for f in m["files"]:
        if (not isinstance(f, dict) or type(f.get("size")) is not int or f["size"] < 0
                or not isinstance(f.get("sha256"), str) or not _SHA.fullmatch(f["sha256"])):
            raise bad("malformed file entry")
        path = safe_rel(f.get("path"))
        if _reserved(path):
            raise MechanicError("UNSAFE_PATH", input=path, reason="reserved path")
        if path in paths:
            raise bad("duplicate path")
        paths.add(path)
    if m["version"] == backup_pack.VERSION:
        expected = _expected_objects(m, m.get("vault_id"), name)
        backup_pack.validate(m.get("packs"), m.get("chunks"), expected, name, _SHA.fullmatch)
    else:
        m.pop("packs", None)
        m.pop("chunks", None)
    return m


def _expected_objects(manifest, vault_id, name):
    if manifest.get("vault_id") != vault_id:
        raise MechanicError("INVALID_SNAPSHOT", snapshot=name, reason="vault id mismatch")
    expected = {}
    for entry in manifest["files"]:
        digest, size = entry["sha256"], entry["size"]
        if digest in expected and expected[digest] != size:
            raise MechanicError("INVALID_SNAPSHOT", snapshot=name, reason="inconsistent object sizes")
        expected[digest] = size
    return expected



def _storage_objects(manifest, vault_id, name):
    expected = _expected_objects(manifest, vault_id, name)
    if "packs" in manifest:
        chunks = {address: size for segments in manifest["chunks"].values() for address, size in segments}
        return {**chunks, **{digest: backup_pack.stored_size(members) for digest, members in manifest["packs"].items()}}
    return expected


def _check_packed_payload(manifest, digest, data):
    if digest in manifest.get("packs", {}):
        for _ in backup_pack.members_of(data, manifest["packs"][digest], sha256):
            pass


def _require_remote(transport):
    if isinstance(transport, LocalTransport) or getattr(transport, "verification_scope", None) != "remote":
        raise MechanicError("BACKUP_SCOPE_UNVERIFIED")


def _check_baseline(path, vault_id, name, pinned, manifest):
    try:
        record = json.loads(_secure_read(_real_base(path), private=True))
    except (OSError, ValueError, MechanicError):
        raise MechanicError("BACKUP_BASELINE_INVALID") from None
    if not isinstance(record, dict) or type(record.get("include_sensitive")) is not bool:
        raise MechanicError("BACKUP_BASELINE_INVALID")
    include_sensitive = record.pop("include_sensitive")
    if record != {"version": VERSION, "vault_id": vault_id, "snapshot": name,
                  "manifest_sha256": sha256(pinned), "files": manifest["files"]}:
        raise MechanicError("BACKUP_BASELINE_MISMATCH")
    return include_sensitive


def verify_snapshot(transport, vault_id, name, full=False, baseline=None):
    """Read-only manifest/address coverage; optional exact byte verification.
    An inventory proves address presence, not the hashes or decryptability of the bytes."""
    if baseline is not None:
        if not full:
            raise MechanicError("INVALID_ARGS", detail="--baseline requires --full")
        _require_remote(transport)
    manifest_key = f"{vault_id}/snapshots/{safe_rel(name)}.json"
    pinned = transport.get(manifest_key)
    manifest = _decode_snapshot(pinned, name)
    if baseline is not None:
        _check_baseline(baseline, vault_id, name, pinned, manifest)
    expected = _storage_objects(manifest, vault_id, name)
    prefix = f"{vault_id}/objects/"
    keys = set(transport.list(prefix))
    missing = sum(prefix + digest not in keys for digest in expected)
    result = {"snapshot": name, "files": len(manifest["files"]), "unique_objects": len(expected),
              "logical_bytes": sum(f["size"] for f in manifest["files"]),
              "missing_objects": missing, "integrity": "not-checked"}
    if "packs" in manifest:
        result.update(unique_objects=len({entry["sha256"] for entry in manifest["files"]}), storage_objects=len(expected))
    if missing:
        if transport.get(manifest_key) != pinned:
            raise MechanicError("BACKUP_MANIFEST_CHANGED", snapshot=name, reason="manifest changed during verification")
        raise MechanicError("BACKUP_INCOMPLETE", **result)
    if full:
        def verify_one(item):
            digest, size = item
            data = fetch_verified(transport, vault_id, digest)
            if len(data) != size:
                raise MechanicError("INVALID_SNAPSHOT", snapshot=name, reason="object size mismatch")
            _check_packed_payload(manifest, digest, data)

        if "packs" in manifest:
            workers = getattr(transport, "backup_parallelism", 1)
            jobs = ((digest, expected[digest]) for digest in manifest["packs"])
            for _ in backup_pack.transfer(verify_one, jobs, workers):
                pass
            _read_segments(transport, vault_id, manifest["chunks"])
        else:
            for item in expected.items():
                verify_one(item)
        result["integrity"] = "verified"
    if transport.get(manifest_key) != pinned:
        raise MechanicError("BACKUP_MANIFEST_CHANGED", snapshot=name, reason="manifest changed during verification")
    return result


def repair_missing(transport, source, vault_id, name, limit=10, include_sensitive=False, sleep=time.sleep, plan=None):
    """Repair only absent addresses in one pinned snapshot, never modify its manifest.
    Caller must exclude other writers; provider requests have no atomic create-if-absent.
    Each batch is bounded, idempotent and stops on observation or provider errors."""
    if not isinstance(source, LocalTransport) or isinstance(transport, LocalTransport) or getattr(transport, "verification_scope", None) != "remote":
        raise MechanicError("BACKUP_SCOPE_UNVERIFIED", reason="repair requires a local source and remote provider transport")
    if not callable(getattr(transport, "put_missing", None)) or not callable(getattr(transport, "repair_session", None)):
        raise MechanicError("BACKUP_REPAIR_UNSUPPORTED", reason="remote adapter has no single-attempt repair capability")
    if type(limit) != int or not 1 <= limit <= 100:
        raise MechanicError("INVALID_ARGS", detail="repair --max-objects must be 1–100")
    with transport.repair_session():
        return _repair_missing_once(transport, source, vault_id, name, limit, include_sensitive, sleep, plan)


def _repair_missing_once(transport, source, vault_id, name, limit, include_sensitive, sleep, plan):
    manifest_key = f"{vault_id}/snapshots/{safe_rel(name)}.json"
    pinned = transport.get(manifest_key)
    if source.get(manifest_key) != pinned:
        raise MechanicError("BACKUP_MANIFEST_CHANGED", snapshot=name, reason="local and remote manifests differ")
    manifest = _decode_snapshot(pinned, name)
    expected = _storage_objects(manifest, vault_id, name)
    sensitive = {entry["sha256"] for entry in manifest["files"]
                 if _sensitive(entry["path"].split("/")[-1]) or SENSITIVE_DIRS.intersection(entry["path"].split("/")[:-1])}
    if "packs" in manifest:
        sensitive_packs = {digest for digest, members in manifest["packs"].items()
                           if any(member in sensitive for member, _ in members)}
        sensitive = sensitive_packs | {address for digest, segments in manifest["chunks"].items()
                                       if digest in sensitive for address, _ in segments}
    prefix = f"{vault_id}/objects/"

    def inventory():
        listed = set(transport.list(prefix))
        return sorted(digest for digest in expected if prefix + digest not in listed)

    if plan is None:
        missing, inventory_scanned, hints_seeded = inventory(), True, False
    else:
        endpoint = getattr(transport, "repair_endpoint_identity", None)
        missing, inventory_scanned, hints_seeded = plan.prepare(pinned, expected, inventory, endpoint=endpoint)
    uploaded, already_present = 0, 0
    try:
        for digest in missing[:limit]:
            if plan is not None:
                plan.assert_current()
            if digest in sensitive and not include_sensitive:
                raise MechanicError("BACKUP_SENSITIVE_REPAIR_REQUIRED", reason="explicit --include-sensitive required")
            payload = fetch_verified(source, vault_id, digest)
            if len(payload) != expected[digest]:
                raise MechanicError("INVALID_SNAPSHOT", snapshot=name, reason="local object size mismatch")
            _check_packed_payload(manifest, digest, payload)
            sleep(0.5)
            if plan is not None and source.get(manifest_key) != pinned:
                raise MechanicError("BACKUP_MANIFEST_CHANGED", snapshot=name, reason="local source manifest changed")
            if transport.get(manifest_key) != pinned:
                raise MechanicError("BACKUP_MANIFEST_CHANGED", snapshot=name, reason="remote manifest changed")
            key = prefix + digest
            try:
                current = transport.get(key)
            except ConnectorError as e:
                if e.code != "not-found":
                    raise
            else:
                if sha256(current) != digest or len(current) != expected[digest]:
                    raise MechanicError("HASH_MISMATCH", sha256=digest, reason="existing remote object differs; use normal repair run")
                already_present += 1
                if plan is not None:
                    plan.done(digest)
                continue
            if transport.exists(key):
                raise MechanicError("BACKUP_REPAIR_CONFLICT", reason="object exists but cannot be read; stop instead of replacing it")
            transport.put_missing(key, payload)
            if fetch_verified(transport, vault_id, digest) != payload:
                raise MechanicError("HASH_MISMATCH", sha256=digest)
            uploaded += 1
            if plan is not None:
                plan.done(digest)
        if plan is not None:
            plan.assert_current()
        if transport.get(manifest_key) != pinned:
            raise MechanicError("BACKUP_MANIFEST_CHANGED", snapshot=name, reason="remote manifest changed")
    except MechanicError as e:
        raise MechanicError(e.code, **{**e.extra, "snapshot": name, "uploaded": uploaded,
                                       "already_present": already_present}) from None
    if plan is not None:
        return {"snapshot": name, "plan_id": plan.id, "inventory_scanned": inventory_scanned, "hints_seeded": hints_seeded,
                "initial_hints": len(missing), "uploaded": uploaded, "already_present": already_present,
                "remaining_hints": len(missing) - uploaded - already_present, "coverage": "verification-required"}
    return {"snapshot": name, "initial_missing": len(missing), "uploaded": uploaded,
            "already_present": already_present, "remaining_missing": len(missing) - uploaded - already_present,
            "coverage": "not-rechecked"}


def fetch_verified(transport, vault_id, digest):
    """-> object bytes; HASH_MISMATCH when content does not match its address."""
    data = transport.get(f"{vault_id}/objects/{digest}")
    if sha256(data) != digest:
        raise MechanicError("HASH_MISMATCH", sha256=digest)
    return data


def is_vault(path):
    return os.path.isfile(os.path.join(path, "anatomy", "anatomy.md"))


def restore_plan_token(transport, vault_id, name, target, plan=None):
    """Bind confirmation to snapshot, target and bytes visible in the preview."""
    plan = plan or plan_restore(transport, vault_id, name, target)
    observed = []
    for category in ("new", "overwrite", "unchanged"):
        for entry in plan[category]:
            rel = entry["path"]
            path = _dest(target, rel)
            exists = os.path.isfile(path)
            if category == "new":
                if os.path.lexists(path):
                    raise MechanicError("RESTORE_PLAN_CHANGED", path=rel)
                digest = None
            else:
                if not exists:
                    raise MechanicError("RESTORE_PLAN_CHANGED", path=rel)
                digest = sha256(_secure_read(path))
                if (category == "unchanged") != (digest == entry["sha256"]):
                    raise MechanicError("RESTORE_PLAN_CHANGED", path=rel)
            observed.append([category, rel, entry["sha256"], digest])
    for rel in plan["local_only"]:
        path = _dest(target, rel)
        observed.append(["local_only", rel, sha256(_secure_read(path))])
    payload = json.dumps([vault_id, name, os.path.abspath(target), plan["manifest_sha256"], plan["source"],
                          plan["include_sensitive"], observed], separators=(",", ":"), ensure_ascii=False)
    return sha256(payload.encode("utf-8"))


def _dest(target, rel):
    """Absolute path of a manifest entry inside target; UNSAFE_PATH when any existing component is a symlink."""
    return _no_links(target, safe_rel(rel).split("/"))


def _only_empty_dirs(path):
    """True for a real directory tree holding no files, links or other entries."""
    if os.path.islink(path) or not os.path.isdir(path):
        return False
    return all(_only_empty_dirs(os.path.join(path, n)) for n in os.listdir(path))


def check_target(target, allowed_stage=None):
    """Restore target must be a vault, or empty/absent; anything else is refused."""
    if os.path.islink(target) or (os.path.exists(target) and not os.path.isdir(target)):
        raise MechanicError("RESTORE_TARGET_REFUSED", reason="target is not a plain directory")
    if os.path.isdir(target) and not is_vault(target) and [n for n in os.listdir(target) if n not in (LOCK_NAME, allowed_stage, PRE_RESTORE) and not _only_empty_dirs(os.path.join(target, n))]:
        raise MechanicError("RESTORE_TARGET_REFUSED", reason="target is not a vault and not empty")


def _check_isolated_target(target, source, allowed=()):
    directory = Path(_real_base(target))
    if not source or not directory.is_dir() or directory.samefile(source) or any(p.samefile(source) for p in directory.parents):
        raise MechanicError("RESTORE_TARGET_REFUSED")
    # The signed journal also writes outside the restore directory.
    keys = (Path.home() / ".gilberto" / "restore-keys").resolve()
    if Path(source).resolve() in (keys, *keys.parents):
        raise MechanicError("RESTORE_TARGET_REFUSED")
    names = set(os.listdir(directory))
    if names - {LOCK_NAME, *allowed}:
        raise MechanicError("RESTORE_TARGET_REFUSED")
    if LOCK_NAME in names:
        try:
            info = (directory / LOCK_NAME).lstat()
        except OSError as error:
            raise MechanicError("RESTORE_TARGET_REFUSED") from error
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise MechanicError("RESTORE_TARGET_REFUSED")


def plan_restore(transport, vault_id, name, target, allowed_stage=None, *, baseline=None, source=None, locked=False):
    """Read-only preview: files that would be new, overwritten or unchanged, plus local-only files that are kept."""
    if os.path.lexists(_journal_path(target)):
        raise MechanicError("RESTORE_RECOVERY_REQUIRED", reason="run recover --confirm before creating a new preview")
    include_sensitive = None
    if baseline is not None:
        _require_remote(transport)
        _check_isolated_target(target, source, (allowed_stage,) if locked else ())
    else:
        check_target(target, allowed_stage)
    pinned = transport.get(f"{vault_id}/snapshots/{safe_rel(name)}.json")
    m = _decode_snapshot(pinned, name)
    _expected_objects(m, vault_id, name)
    if baseline is not None:
        include_sensitive = _check_baseline(baseline, vault_id, name, pinned, m)
    paths = [f["path"] for f in m["files"]]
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
        "manifest_sha256": sha256(pinned), "source": source, "include_sensitive": include_sensitive,
        "packs": m.get("packs"), "chunks": m.get("chunks"),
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




def _read_segments(transport, vault_id, chunks, output=None):
    def download(segment):
        if segment is None:
            return None
        digest, size = segment
        data = fetch_verified(transport, vault_id, digest)
        if len(data) != size:
            raise MechanicError("HASH_MISMATCH", sha256=digest, reason="chunk size differs from manifest")
        return data

    def jobs():
        seen = set()
        for segments in chunks.values():
            for digest, size in segments:
                yield None if digest in seen else (digest, size)
                seen.add(digest)

    uses = Counter(digest for segments in chunks.values() for digest, _ in segments)
    positions = {}
    workers = getattr(transport, "backup_parallelism", 1)
    with contextlib.ExitStack() as resources:
        shared = any(count > 1 for count in uses.values())
        cache = resources.enter_context(_temporary_payloads("BACKUP_TEMP_IO")) if shared else None
        data = resources.enter_context(contextlib.closing(backup_pack.transfer(download, jobs(), workers)))
        for digest, segments in chunks.items():
            whole = hashlib.sha256()
            with output(digest) if output is not None else contextlib.nullcontext() as handle:
                for address, size in segments:
                    block = next(data)
                    try:
                        if block is None:
                            cache.seek(positions[address])
                            block = cache.read(size)
                        elif uses[address] > 1:
                            positions[address] = cache.seek(0, os.SEEK_END)
                            cache.write(block)
                    except OSError as error:
                        raise MechanicError("BACKUP_TEMP_IO", reason=error.strerror) from error
                    if len(block) != size:
                        raise MechanicError("BACKUP_TEMP_IO", reason="cached chunk has incorrect size")
                    whole.update(block)
                    if handle is not None:
                        handle.write(block)
            if whole.hexdigest() != digest:
                raise MechanicError("HASH_MISMATCH", sha256=digest, reason="chunks do not match original file")
        next(data, None)


def _stage_packs(transport, vault_id, items, stage, packs, chunks):
    incoming = {}
    for entry in items:
        incoming.setdefault(entry["sha256"], []).append(entry["path"])
    def destination(path):
        out = os.path.join(stage, *path.split("/"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        return out

    def download(digest):
        return fetch_verified(transport, vault_id, digest)

    selected = [digest for digest, members in packs.items() if any(member in incoming for member, _ in members)]
    readers = backup_pack.transfer(download, selected, getattr(transport, "backup_parallelism", 1))
    with contextlib.closing(readers):
        for digest, data in zip(selected, readers):
            for member, value in backup_pack.members_of(data, packs[digest], sha256):
                for path in incoming.get(member, ()):
                    with open(destination(path), "wb") as handle:
                        handle.write(value)

    selected_chunks = {digest: segments for digest, segments in chunks.items() if digest in incoming}
    _read_segments(transport, vault_id, selected_chunks, lambda digest: open(destination(incoming[digest][0]), "wb"))
    for digest in selected_chunks:
        for path in incoming[digest][1:]:
            shutil.copyfile(destination(incoming[digest][0]), destination(path))


def _mkdirs(base, parts, made):
    """Create `parts` under `base` one level at a time, refusing a symlink before any write; new dirs are appended to `made`."""
    cur = base
    for p in parts:
        cur = os.path.join(cur, p)
        if os.path.islink(cur):
            raise MechanicError("UNSAFE_PATH", input="/".join(parts), reason="symlink")
        if not os.path.isdir(cur):
            os.mkdir(cur)
            _sync_dir(os.path.dirname(cur))
            made.append(cur)


def _aside_dir(target, ts):
    """Fresh `_pre-restore/<ts>[-n]` (never reuses an earlier copy, never through a symlink) -> relative name."""
    _mkdirs(target, [PRE_RESTORE], [])
    name, i = ts, 0
    while os.path.lexists(os.path.join(target, PRE_RESTORE, name)):
        i += 1
        name = f"{ts}-{i}"
    os.mkdir(os.path.join(target, PRE_RESTORE, name))
    _sync_dir(os.path.join(target, PRE_RESTORE))
    return f"{PRE_RESTORE}/{name}"


def _secure_unlink(path):
    """Unlink under opened no-follow directories on POSIX; Windows uses path rechecks."""
    parent, name = os.path.split(os.path.abspath(path))
    if os.name == "nt":
        _real_base(parent)
        _no_links(parent, [name])
        os.unlink(path)
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(os.path.sep, flags)
    try:
        for part in parent.split(os.path.sep):
            if not part:
                continue
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        os.unlink(name, dir_fd=fd)
        os.fsync(fd)
    finally:
        os.close(fd)


def _secure_dir(path):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(os.path.sep, flags)
    try:
        for part in os.path.abspath(path).split(os.path.sep):
            if part:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _replace_posix(source, dest, expected=None, new=False):
    source_fd = _secure_dir(os.path.dirname(source))
    dest_fd = None
    try:
        dest_fd = _secure_dir(os.path.dirname(dest))
        info = os.stat(os.path.basename(source), dir_fd=source_fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("restore source is not a regular file")
        if new:
            os.link(os.path.basename(source), os.path.basename(dest), src_dir_fd=source_fd, dst_dir_fd=dest_fd, follow_symlinks=False)
            os.unlink(os.path.basename(source), dir_fd=source_fd)
        else:
            os.replace(os.path.basename(source), os.path.basename(dest), src_dir_fd=source_fd, dst_dir_fd=dest_fd)
        verified = os.open(os.path.basename(dest), os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dest_fd)
        with os.fdopen(verified, "rb") as check:
            if expected is not None and sha256(check.read()) != expected:
                raise OSError("staged file changed during apply")
        os.fsync(dest_fd)
        os.fsync(source_fd)
        live_fd = _secure_dir(os.path.dirname(dest))
        try:
            live, opened = os.fstat(live_fd), os.fstat(dest_fd)
            if (live.st_dev, live.st_ino) != (opened.st_dev, opened.st_ino):
                raise OSError("restore parent changed during apply")
        finally:
            os.close(live_fd)
    finally:
        if dest_fd is not None:
            os.close(dest_fd)
        os.close(source_fd)


def _rollback_copy_posix(dest, saved, expected):
    dest_fd = _secure_dir(os.path.dirname(dest))
    source_fd = None
    tmp = ".restore-rollback-" + _rand.token_hex(8)
    try:
        source_fd = _secure_dir(os.path.dirname(saved))
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=dest_fd)
        try:
            source = os.open(os.path.basename(saved), os.O_RDONLY | os.O_NOFOLLOW, dir_fd=source_fd)
            with os.fdopen(source, "rb") as inp, os.fdopen(fd, "wb") as out:
                info = os.fstat(inp.fileno())
                shutil.copyfileobj(inp, out)
                out.flush()
                os.fchmod(out.fileno(), stat.S_IMODE(info.st_mode))
                os.utime(out.fileno(), ns=(info.st_atime_ns, info.st_mtime_ns))
                os.fsync(out.fileno())
            check = os.open(tmp, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dest_fd)
            with os.fdopen(check, "rb") as f:
                if expected is not None and sha256(f.read()) != expected:
                    raise OSError("pre-restore copy changed during recovery")
            os.replace(tmp, os.path.basename(dest), src_dir_fd=dest_fd, dst_dir_fd=dest_fd)
            os.fsync(dest_fd)
            live_fd = _secure_dir(os.path.dirname(dest))
            try:
                live, opened = os.fstat(live_fd), os.fstat(dest_fd)
                if (live.st_dev, live.st_ino) != (opened.st_dev, opened.st_ino):
                    raise OSError("restore parent changed during recovery")
            finally:
                os.close(live_fd)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=dest_fd)
    finally:
        if source_fd is not None:
            os.close(source_fd)
        os.close(dest_fd)


def _rollback(done, made):
    errors = []
    for entry in reversed(done):
        dest, saved = entry[:2]
        expected = entry[2] if len(entry) > 2 else None
        try:
            if saved and os.name != "nt":
                _rollback_copy_posix(dest, saved, expected)
            elif saved:
                _real_base(os.path.dirname(dest))
                _no_links(os.path.dirname(dest), [os.path.basename(dest)])
                tmp = dest + ".restore-rollback-" + _rand.token_hex(8)
                fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
                try:
                    with os.fdopen(fd, "wb") as out, open(saved, "rb") as source:
                        shutil.copyfileobj(source, out)
                        out.flush()
                        os.fsync(out.fileno())
                    with open(tmp, "rb") as check:
                        if expected is not None and sha256(check.read()) != expected:
                            raise OSError("pre-restore copy changed during recovery")
                    shutil.copystat(saved, tmp, follow_symlinks=False)
                    _real_base(os.path.dirname(dest))
                    _no_links(os.path.dirname(dest), [os.path.basename(dest)])
                    os.replace(tmp, dest)
                    _sync_dir(os.path.dirname(dest))
                finally:
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(tmp)
            elif os.path.lexists(dest):
                _secure_unlink(dest)
        except OSError as e:
            errors.append(str(e))
    if errors:
        raise MechanicError("RESTORE_ROLLBACK_FAILED", reason="; ".join(errors))
    for d in reversed(made):
        with contextlib.suppress(OSError):
            os.rmdir(d)


def _sync_dir(path):
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _journal_path(target):
    return os.path.join(target, STAGING + "journal.json")


@contextlib.contextmanager
def _secure_open(path, private=False):
    if os.name == "nt":
        if os.path.islink(path):
            raise MechanicError("UNSAFE_PATH", input=path)
        with open(path, "rb") as f:
            yield f
        return
    try:
        directory = _secure_dir(os.path.dirname(path))
    except (NotADirectoryError, OSError) as e:
        if isinstance(e, NotADirectoryError) or getattr(e, "errno", None) == errno.ELOOP:
            raise MechanicError("UNSAFE_PATH", input=path) from e
        raise
    try:
        fd = os.open(os.path.basename(path), os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or (private and (info.st_uid != os.getuid() or info.st_mode & 0o077)):
                raise MechanicError("RESTORE_JOURNAL_INVALID", reason="unsafe recovery file")
            yield f
    finally:
        os.close(directory)


def _secure_read(path, private=False):
    with _secure_open(path, private) as handle:
        return handle.read()


def _recovery_key(target, create):
    home = os.path.expanduser("~")
    directory = os.path.join(home, ".gilberto", "restore-keys")
    try:
        if os.path.commonpath([os.path.realpath(target), os.path.realpath(directory)]) == os.path.realpath(target):
            raise MechanicError("RESTORE_JOURNAL_INVALID", reason="recovery key must be outside vault")
    except ValueError:
        pass
    for component in (os.path.join(home, ".gilberto"), directory):
        if os.path.lexists(component):
            info = os.lstat(component)
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                raise MechanicError("UNSAFE_PATH", input=component)
        else:
            os.mkdir(component, 0o700)
            _sync_dir(os.path.dirname(component))
    if os.name != "nt":
        parent_info = os.stat(os.path.dirname(directory), follow_symlinks=False)
        if parent_info.st_uid != os.getuid() or parent_info.st_mode & 0o022:
            raise MechanicError("RESTORE_JOURNAL_INVALID", reason="recovery key parent is writable by other users")
        info = os.stat(directory, follow_symlinks=False)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise MechanicError("RESTORE_JOURNAL_INVALID", reason="recovery key directory is not private")
    keyfile = os.path.join(directory, hashlib.sha256(os.path.abspath(target).encode()).hexdigest())
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    if create:
        directory_fd = _secure_dir(directory) if os.name != "nt" else None
        try:
            try:
                fd = os.open(os.path.basename(keyfile) if directory_fd is not None else keyfile, flags, 0o600, **({"dir_fd": directory_fd} if directory_fd is not None else {}))
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "wb") as f:
                    f.write(_rand.token_bytes(32))
                    f.flush()
                    os.fsync(f.fileno())
                if directory_fd is not None:
                    os.fsync(directory_fd)
        finally:
            if directory_fd is not None:
                os.close(directory_fd)
    if os.path.islink(keyfile):
        raise MechanicError("UNSAFE_PATH", input=keyfile)
    if os.name != "nt" and os.path.exists(keyfile):
        info = os.stat(keyfile, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise MechanicError("RESTORE_JOURNAL_INVALID", reason="recovery key is not private")
    try:
        key = _secure_read(keyfile, private=True)
    except OSError as e:
        raise MechanicError("RESTORE_JOURNAL_INVALID", reason="missing recovery key") from e
    if len(key) != 32:
        raise MechanicError("RESTORE_JOURNAL_INVALID", reason="invalid recovery key")
    return key


def _write_journal(target, entries, stage=None):
    path = _journal_path(target)
    key = _recovery_key(target, True)
    if stage is not None:
        os.makedirs(os.path.join(target, stage), exist_ok=True)
    info = os.stat(os.path.join(target, stage), follow_symlinks=False) if stage is not None else None
    record = {"entries": entries, "stage": stage, "stage_identity": [info.st_dev, info.st_ino]} if stage is not None else entries
    payload = json.dumps(record, sort_keys=True, separators=(",", ":"))
    data = json.dumps({"entries": entries, **({"stage": stage, "stage_identity": record["stage_identity"]} if stage is not None else {}), "mac": hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()})
    tmp = path + "." + _rand.token_hex(8) + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        _sync_dir(target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


def _recover_locked(target):
    path = _journal_path(target)
    if not os.path.lexists(path):
        return
    if os.path.islink(path):
        raise MechanicError("UNSAFE_PATH", input=path)
    try:
        journal = json.loads(_secure_read(path).decode("utf-8"))
        entries = journal["entries"]
        record = {"entries": entries, "stage": journal["stage"], "stage_identity": journal["stage_identity"]} if "stage" in journal else entries
        payload = json.dumps(record, sort_keys=True, separators=(",", ":"))
        mac = hmac.new(_recovery_key(target, False), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, journal["mac"]):
            raise ValueError("bad signature")
    except (OSError, ValueError, TypeError, KeyError) as e:
        raise MechanicError("RESTORE_JOURNAL_INVALID", reason="invalid journal") from e
    stage = journal.get("stage")
    if stage is not None:
        if not isinstance(stage, str) or not stage.startswith(STAGING) or "/" in stage or "\\" in stage or stage in (".", ".."):
            raise MechanicError("RESTORE_JOURNAL_INVALID", reason="invalid staging directory")
        stage_path = os.path.join(target, stage)
        if os.path.islink(stage_path):
            raise MechanicError("UNSAFE_PATH", input=stage_path)
        if os.path.lexists(stage_path):
            st = os.stat(stage_path, follow_symlinks=False)
            if [st.st_dev, st.st_ino] != journal.get("stage_identity") or not st.st_ino:
                raise MechanicError("RESTORE_RECOVERY_CONFLICT", path=stage_path, reason="staging directory identity changed; preserve it and resolve manually")
            if not os.path.isdir(stage_path):
                raise MechanicError("RESTORE_RECOVERY_CONFLICT", path=stage_path, reason="staging path is not a directory; preserve it and resolve manually")
    elif any(n.startswith(STAGING) and os.path.isdir(os.path.join(target, n)) for n in os.listdir(target)):
        raise MechanicError("RESTORE_RECOVERY_CONFLICT", path=target, reason="legacy journal has no authenticated staging directory; preserve it and resolve manually")
    done, quarantine = [], []
    for item in entries:
        rel = safe_rel(item["path"])
        dest = _dest(target, rel)
        saved = item.get("saved")
        if saved:
            safe_rel(saved)
            if not saved.startswith(PRE_RESTORE + "/"):
                raise MechanicError("UNSAFE_PATH", input=saved)
            saved = _dest(target, saved)
            with open(saved, "rb") as f:
                if sha256(f.read()) != item.get("saved_sha256"):
                    raise MechanicError("HASH_MISMATCH", path=rel, reason="pre-restore copy corrupted")
        if saved is None and os.path.lexists(dest):
            if os.path.islink(dest) or not os.path.isfile(dest) or not item.get("applied_sha256") or sha256(_secure_read(dest)) != item["applied_sha256"]:
                raise MechanicError("RESTORE_RECOVERY_CONFLICT", path=dest, reason="preserve this file outside the vault, then retry confirmed recovery")
            quarantine.append((dest, rel))
        if saved is not None and os.path.exists(dest) and item.get("applied_sha256"):
            with open(dest, "rb") as current:
                current_hash = sha256(current.read())
            if current_hash not in (item["saved_sha256"], item["applied_sha256"]):
                raise MechanicError("RESTORE_RECOVERY_CONFLICT", path=dest, reason="move this edited file safely outside the vault, preserve its contents, then retry confirmed recovery on the same machine and account")
        done.append((dest, saved, item.get("saved_sha256")))
    leftovers = []
    if stage is not None and os.path.isdir(stage_path):
        for base, dirs, names in os.walk(stage_path):
            for n in names + [d for d in dirs if os.path.islink(os.path.join(base, d))]:
                p = os.path.join(base, n)
                if os.path.islink(p) or not os.path.isfile(p):
                    raise MechanicError("RESTORE_RECOVERY_CONFLICT", path=p, reason="unexpected staging entry; preserve it outside the vault and retry recovery")
                leftovers.append((p, "staging/" + os.path.relpath(p, stage_path).replace(os.sep, "/")))
    if quarantine or leftovers:
        ts = datetime.datetime.now(datetime.timezone.utc).strftime(SNAPSHOT_FMT)
        aside = os.path.join(target, *_aside_dir(target, ts).split("/"))
        for p, rel in [(d, "restored/" + r) for d, r in quarantine] + leftovers:
            parts = rel.split("/")
            _mkdirs(aside, parts[:-1], [])
            out = os.path.join(aside, *parts)
            if os.name == "nt":
                os.replace(p, out)
            else:
                _replace_posix(p, out, None, True)
    _rollback(done, [])
    # Journal entries record planned directories before creation, so their presence
    # after a crash does not prove that this restore created them. Preserve them.
    if stage is not None and os.path.isdir(stage_path):
        for base, dirs, _ in os.walk(stage_path, topdown=False):
            os.rmdir(base)
    os.unlink(path)
    _sync_dir(target)


def recover_restore(target):
    with lock(target):
        _recover_locked(target)


def _check_restore_files(directory, expected, staged=False):
    """Re-read every file on disk, including separate copies of the same object."""
    mismatch = "HASH_MISMATCH" if staged else "RESTORE_MISMATCH"
    try:
        actual, excluded = _inventory(_real_base(directory), include_sensitive=True)
    except MechanicError as e:
        if e.code in ("BACKUP_SOURCE_CHANGED", "BACKUP_READ_FAILED"):
            raise MechanicError(mismatch) from e
        raise
    by_path = lambda entries: {e["path"]: (e["size"], e["sha256"]) for e in entries}
    if by_path(actual) != by_path(expected) or any(staged or e["path"] != LOCK_NAME for e in excluded):
        raise MechanicError(mismatch)


def apply_restore(transport, vault_id, name, target, now=None, expected_plan=None, *, baseline=None, source=None):
    """Stage and verify, then apply with a signed recovery journal and pre-restore copies.

    Explicit recovery is required before a new preview after process termination. POSIX files and
    directories are fsynced; Windows power-loss durability is not verified.
    Path rechecks reduce but do not eliminate concurrent symlink races.
    """
    def check_confirmation(plan):
        if expected_plan is not None and not hmac.compare_digest(restore_plan_token(transport, vault_id, name, target, plan), expected_plan):
            raise MechanicError("RESTORE_PLAN_CHANGED", reason="request a new preview")

    if os.path.lexists(_journal_path(target)):
        raise MechanicError("RESTORE_RECOVERY_REQUIRED", reason="run recover --confirm before restoring")
    if baseline is not None and not expected_plan:
        raise MechanicError("INVALID_ARGS")
    if expected_plan is not None:
        # Reject stale previews before creating the target or its persistent lock.
        check_confirmation(plan_restore(transport, vault_id, name, target, baseline=baseline, source=source))
    else:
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
            plan = plan_restore(transport, vault_id, name, target, baseline=baseline, source=source, locked=True)
            check_confirmation(plan)
            approved = {f["path"]: sha256(_secure_read(_dest(target, f["path"]))) for f in plan["overwrite"]}
            check_confirmation(plan)
            stage = os.path.join(target, f"{STAGING}{ts}-{_rand.token_hex(3)}")
            incoming = plan["new"] + plan["overwrite"]
            try:
                if plan["packs"] is None:
                    _stage(transport, vault_id, incoming, stage)
                else:
                    _stage_packs(transport, vault_id, incoming, stage, plan["packs"], plan["chunks"])
                if expected_plan is not None:
                    current = plan_restore(transport, vault_id, name, target, os.path.basename(stage),
                                           baseline=baseline, source=source, locked=True)
                    check_confirmation(current)
                if incoming:
                    _check_restore_files(stage, incoming, staged=True)
                if plan["overwrite"]:
                    aside_rel = _aside_dir(target, ts)
                    aside = os.path.join(target, *aside_rel.split("/"))
                    for f in plan["overwrite"]:
                        parts = f["path"].split("/")
                        _mkdirs(aside, parts[:-1], [])
                        saved = os.path.join(aside, *parts)
                        original = _dest(target, f["path"])
                        if os.name == "nt":
                            shutil.copy2(original, saved)
                        else:
                            _rollback_copy_posix(saved, original, None)
                overwritten = {f["path"] for f in plan["overwrite"]}
                entries = [{"path": f["path"], "saved": f"{aside_rel}/{f['path']}" if f["path"] in overwritten else None, "applied_sha256": f["sha256"]} for f in incoming]
                for entry in entries:
                    if entry["saved"]:
                        with open(os.path.join(target, *entry["saved"].split("/")), "rb") as saved_file:
                            entry["saved_sha256"] = sha256(saved_file.read())
                            os.fsync(saved_file.fileno())
                        _sync_dir(os.path.dirname(saved_file.name))
                _write_journal(target, entries, stage=os.path.basename(stage))
                for f in incoming:
                    parts = f["path"].split("/")
                    _mkdirs(target, parts[:-1], made)
                    dest = _dest(target, f["path"])
                    saved = os.path.join(aside, *parts) if f["path"] in overwritten else None
                    if saved is not None and sha256(_secure_read(dest)) != approved[f["path"]]:
                        raise MechanicError("RESTORE_PLAN_CHANGED", path=dest, reason="file changed; request a new preview")
                    staged_path = os.path.join(stage, *parts)
                    with open(staged_path, "rb") as staged_file:
                        os.fsync(staged_file.fileno())
                    _real_base(os.path.dirname(dest))
                    _dest(target, f["path"])
                    if os.name == "nt":
                        if saved is None:
                            os.link(staged_path, dest, follow_symlinks=False)
                            os.unlink(staged_path)
                        else:
                            os.replace(staged_path, dest)
                        _sync_dir(os.path.dirname(dest))
                    else:
                        _replace_posix(staged_path, dest, f["sha256"], saved is None)
                    done.append((dest, saved))
                os.unlink(_journal_path(target))
                _sync_dir(target)
            except BaseException as e:
                _rollback(done, made)
                # Keep the authenticated journal: a failed replace may have changed
                # its target before the error was reported. Explicit recovery decides.
                if isinstance(e, OSError) and e.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise MechanicError("UNSAFE_PATH", input=e.filename, reason="symlink or non-directory in path") from e
                if isinstance(e, OSError):
                    raise MechanicError("RESTORE_FAILED", reason=e.strerror, pre_restore=aside_rel) from e
                raise
            finally:
                shutil.rmtree(stage, ignore_errors=True)
            if baseline is not None:
                # Placement is complete. Never roll back files a concurrent writer may now own.
                if _inventory(source, plan["include_sensitive"])[0] != incoming:
                    raise MechanicError("BACKUP_SOURCE_CHANGED")
                _check_restore_files(target, incoming)
                return {"snapshot": name, "files": len(incoming), "logical_bytes": sum(f["size"] for f in incoming)}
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
