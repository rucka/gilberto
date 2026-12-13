import datetime
import hashlib
import os
import re
import shutil
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import atomic_write, frontmatter, result, url_validate, validate, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "intelligence"
UNCATEGORIZED = "_uncategorized"
MEDIA = ("mp4", "mov", "mkv", "webm", "m4a", "mp3", "wav")
EXT = re.compile(r"[a-z0-9]{1,10}")
URL = re.compile(r"https?://", re.I)


def _parse(argv):
    p = result.ArgParser(prog="gilberto-capability-intelligence-archive-source")
    for k in ("topic", "source", "entity", "file", "ref"):
        p.add_argument(f"--{k}")
    return p.parse_args(argv)


def _entity(root, t, s, e):
    """-> vault-relative path of `<e>.md` or promoted `<e>/<e>.md`."""
    for rel in (f"{PILLAR}/{t}/{s}/{e}.md", f"{PILLAR}/{t}/{s}/{e}/{e}.md"):
        if os.path.isfile(vault_io.resolve(root, rel)):
            return rel
    raise MechanicError("ENTITY_NOT_FOUND", entity=e)


def _ref(value):
    """http(s) URL or absolute path string; never opened."""
    if not value:
        raise MechanicError("INVALID_ARGS", reason="empty ref")
    if URL.match(value):
        try:
            return url_validate.validate_url(value)
        except MechanicError as e:
            raise MechanicError("INVALID_ARGS", reason=e.extra.get("reason"), input=value)
    if not os.path.isabs(value):
        raise MechanicError("INVALID_ARGS", reason="ref must be an http(s) URL or absolute path", input=value)
    return value


def _mode(a):
    """-> ("ref", value) | ("file", path, ext)."""
    if (a.file is None) == (a.ref is None):
        raise MechanicError("INVALID_ARGS", reason="exactly one of --file / --ref required")
    if a.ref is not None:
        return "ref", _ref(a.ref)
    ext = os.path.splitext(a.file)[1][1:].lower()
    if ext in MEDIA:
        return "ref", _ref(a.file)
    if not EXT.fullmatch(ext):
        raise MechanicError("INVALID_ARGS", reason="file needs an extension matching ^[a-z0-9]{1,10}$", input=a.file)
    return "file", a.file, ext


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _source(root, path):
    if not os.path.isabs(path):
        raise MechanicError("INVALID_PATH", input=path)
    real = vault_io.resolve(root, path)  # abs path: realpath, rejected when outside root (symlink escape too)
    if not os.path.isfile(real):
        raise MechanicError("INVALID_PATH", input=path)
    return real


def _link(root, rel, value, copy_of):
    """Set `original` (+ `updated`) on the entity; copy_of = (src, dest_rel) copied first, one rollback unit."""
    note = vault_io.resolve(root, rel)
    with open(note, encoding="utf-8", newline="") as f:
        text = f.read()
    have = frontmatter.parse(text.replace("\r\n", "\n"))[0].get("original")
    dest = None
    if copy_of:
        src, dest_rel = copy_of
        dest = vault_io.resolve(root, dest_rel)
        if os.path.lexists(dest) and (not os.path.isfile(dest) or _sha(dest) != _sha(src)):
            raise MechanicError("CONFLICT", path=dest_rel)
    if have is not None and have != value:
        raise MechanicError("CONFLICT", path=rel, original=have)
    copy = dest is not None and not os.path.lexists(dest)
    if have == value and not copy:
        result.log("skipped (idempotent)")
        return [], [rel]
    today = datetime.date.today().isoformat()
    new = frontmatter.set_key(frontmatter.set_key(text, "original", value), "updated", today)
    written = []
    try:
        with atomic_write.Transaction() as tx:
            if copy:
                tx.mkdir(os.path.dirname(dest))
                tmp = f"{dest}.tmp.{os.getpid()}"
                try:
                    shutil.copyfile(src, tmp)
                    os.link(tmp, dest)
                    tx.files.append(dest)
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                written.append(dest_rel)
            tx.write(note, new)  # entity last: failure rolls the copy back
    except OSError as e:
        raise MechanicError("WRITE_FAILED", path=rel, detail=str(e))
    return written + [rel], []


def _run(argv, env):
    a = _parse(argv)
    root = vault_io.vault_root(env)
    for v in (a.topic, a.source, a.entity):
        if v is None:
            raise MechanicError("INVALID_ARGS", reason="--topic, --source, --entity required")
    if a.topic != UNCATEGORIZED:
        validate.slug(a.topic)
    validate.slug(a.source)
    validate.slug(a.entity)
    mode = _mode(a)
    rel = _entity(root, a.topic, a.source, a.entity)
    if mode[0] == "ref":
        return _link(root, rel, mode[1], None)
    src = _source(root, mode[1])
    dest_rel = f"{PILLAR}/{a.topic}/{a.source}/_sources/{a.entity}.{mode[2]}"
    return _link(root, rel, f"[[{dest_rel}]]", (src, dest_rel))


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
