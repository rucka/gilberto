"""Private, atomic resumable repair hints. A plan never grants write authority."""
import json
import os
import stat

from . import backup
from .connector import ConnectorError
from .result import MechanicError


VERSION = 1


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _strict_object(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("duplicate checkpoint key")
        record[key] = value
    return record


def _plan_error(reason):
    return MechanicError("BACKUP_REPAIR_PLAN_INVALID", reason=reason)


def _inside(parent, child):
    try:
        return os.path.commonpath([parent, child]) == parent
    except ValueError:  # e.g. different Windows drives
        return False


class RepairPlan:
    """One local checkpoint per vault/destination-name/snapshot.

    The remaining entries are hints, not a statement of remote presence or
    absence. The repair mechanic must still verify each object and manifest.
    """

    def __init__(self, *, home, root, source, destination, vault_id, snapshot, refresh=False):
        if not os.path.isabs(home):
            raise _plan_error("plan home must be an absolute local path")
        self.identity = {
            "vault_id": vault_id,
            "snapshot": snapshot,
            "destination": {k: destination[k] for k in ("name", "kind", "target")},
            "root": os.path.abspath(root),
            "source": os.path.abspath(source),
        }
        # Stable selection deliberately excludes mutable target/source paths:
        # changing either on a named destination must reject the old plan,
        # not silently create a new one at a different file name.
        selection = [vault_id, destination["name"], snapshot]
        self.id = backup.sha256(_encoded(selection))
        self.key = self.id + ".json"
        self.directory = os.path.abspath(os.path.join(home, ".gilberto", "repair-plans"))
        real_dir = os.path.realpath(self.directory)
        if any(_inside(os.path.realpath(p), real_dir) for p in (root, source)):
            raise _plan_error("repair plan must be outside the vault and source store")
        backup._real_base(self.directory)
        self.store = backup.LocalTransport(self.directory)
        self.refresh = refresh
        self._raw = None
        self._record = None
        self._expected = None
        self._bound = None

    def _directories(self, *, create):
        """Check the generated, owner-private path, without following symlinks."""
        backup._real_base(self.directory)
        parent = os.path.dirname(self.directory)
        for component, private in ((parent, False), (self.directory, True)):
            if not os.path.lexists(component):
                if not create:
                    return False
                try:
                    os.mkdir(component, 0o700)
                    backup._sync_dir(os.path.dirname(component))
                except OSError:
                    raise MechanicError("BACKUP_REPAIR_PLAN_IO", reason="cannot create private plan directory") from None
            try:
                info = os.lstat(component)
            except OSError:
                raise MechanicError("BACKUP_REPAIR_PLAN_IO", reason="cannot inspect plan directory") from None
            if not stat.S_ISDIR(info.st_mode):
                raise _plan_error("unsafe plan directory")
            if os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & (0o077 if private else 0o022)):
                raise _plan_error("plan directory is not private")
        return True

    def _read(self):
        if not self._directories(create=False):
            return None
        path = self.store._path(self.key)
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return None
        except OSError:
            raise MechanicError("BACKUP_REPAIR_PLAN_IO", reason="cannot inspect repair plan") from None
        if not stat.S_ISREG(info.st_mode) or (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077)):
            raise _plan_error("plan file is not private and regular")
        if info.st_size > self._bound:
            raise _plan_error("plan exceeds the manifest-derived size bound")
        try:
            raw = self.store.get(self.key)
        except (ConnectorError, OSError):
            raise MechanicError("BACKUP_REPAIR_PLAN_IO", reason="cannot read repair plan") from None
        if len(raw) > self._bound:
            raise _plan_error("plan exceeds the manifest-derived size bound")
        return raw

    def _validate(self, record, digest):
        if not isinstance(record, dict) or set(record) != {"version", "identity", "manifest_sha256", "pending"}:
            raise _plan_error("invalid checkpoint schema")
        if type(record["version"]) is not int or record["version"] != VERSION or record["identity"] != self.identity:
            raise _plan_error("plan does not match selected repair identity")
        if record["manifest_sha256"] != digest:
            raise MechanicError("BACKUP_MANIFEST_CHANGED", reason="plan manifest digest changed")
        hints = record["pending"]
        if (not isinstance(hints, list) or any(not isinstance(d, str) or d not in self._expected for d in hints)
                or hints != sorted(set(hints))):
            raise _plan_error("plan contains invalid, duplicate or foreign object hints")
        return record

    def _save(self, record):
        self._directories(create=True)
        if self._read() != self._raw:
            raise MechanicError("BACKUP_REPAIR_PLAN_CHANGED", reason="checkpoint changed during repair")
        data = _encoded(record)
        try:
            self.store.put(self.key, data)
            backup._sync_dir(self.directory)
        except (ConnectorError, OSError):
            raise MechanicError("BACKUP_REPAIR_PLAN_IO", reason="checkpoint write failed; stop and recheck") from None
        if self._read() != data:
            raise MechanicError("BACKUP_REPAIR_PLAN_IO", reason="checkpoint readback differs")
        self._raw, self._record = data, record

    def prepare(self, pinned, expected, inventory):
        """Read a validated checkpoint, or enumerate exactly once if new/refresh."""
        self._expected = set(expected)
        digest = backup.sha256(pinned)
        self._bound = 16_384 + 70 * len(expected)
        self._raw = self._read()
        if self._raw is not None:
            try:
                record = json.loads(self._raw, object_pairs_hook=_strict_object)
            except (ValueError, UnicodeError):
                raise _plan_error("malformed checkpoint JSON") from None
            self._record = self._validate(record, digest)
            if not self.refresh:
                return list(record["pending"]), False
        pending = inventory()
        record = {"version": VERSION, "identity": self.identity, "manifest_sha256": digest, "pending": pending}
        self._validate(record, digest)
        self._save(record)
        return list(pending), True

    def assert_current(self):
        if self._read() != self._raw:
            raise MechanicError("BACKUP_REPAIR_PLAN_CHANGED", reason="checkpoint changed during repair")

    def done(self, digest):
        """Advance only after the caller has validated a complete remote object."""
        pending = self._record["pending"]
        if not pending or pending[0] != digest:
            raise MechanicError("BACKUP_REPAIR_PLAN_CHANGED", reason="checkpoint hint order changed")
        self._save({**self._record, "pending": pending[1:]})
