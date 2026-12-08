import datetime
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import frontmatter, result, scopes, vault_io  # noqa: E402
from _lib.atomic_write import Transaction, atomic_write  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

_LINK = re.compile(r"(!?\[\[)([^\]|#\n]+?)(\\(?=\|))?([#|][^\]\n]*)?(\]\])")


def _read(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except UnicodeDecodeError:
        return None


def _files(root, top):
    base = os.path.join(root, top)
    for d, dirs, names in os.walk(base):
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for n in sorted(names):
            p = os.path.join(d, n)
            if not os.path.islink(p):
                yield os.path.relpath(p, root).replace(os.sep, "/")


def _plan(root, slug, to):
    """-> {old rel: new rel} for every file to move (a folder-note's `.<name>.json` sidecar travels with it)."""
    moves = {}
    if to == "folder":
        for pillar in scopes.CONTENT_PILLARS:
            for rel in _files(root, pillar):
                if not rel.endswith(".md"):
                    continue
                text = _read(os.path.join(root, rel))
                fm = frontmatter.parse(text.replace("\r\n", "\n"))[0] if text is not None else {}
                if fm.get("scope") in (slug, [slug]):
                    moves[rel] = f"scopes/{slug}/{rel}"
                    parts = rel.split("/")
                    side = "/".join(parts[:-1] + [f".{parts[-1][:-3]}.json"])
                    if len(parts) > 2 and parts[-2] == parts[-1][:-3] and os.path.isfile(os.path.join(root, side)):
                        moves[side] = f"scopes/{slug}/{side}"
    else:
        prefix = f"scopes/{slug}/"
        for pillar in scopes.CONTENT_PILLARS:
            for rel in _files(root, prefix + pillar):
                moves[rel] = rel[len(prefix):]
    return moves


def _rewrite(text, links):
    def sub(m):
        target = m.group(2).strip()
        key = target[:-3] if target.endswith(".md") else target
        if key not in links:
            return m.group(0)
        new = links[key] + (".md" if target.endswith(".md") else "")
        return f"{m.group(1)}{new}{m.group(3) or ''}{m.group(4) or ''}{m.group(5)}"

    return _LINK.sub(sub, text)


def _run(argv, env):
    p = result.ArgParser(prog="mechanic-scope-move")
    p.add_argument("--slug", required=True)
    p.add_argument("--to", required=True)
    a = p.parse_args(argv)
    root = vault_io.vault_root(env)
    if a.to not in scopes.LAYOUTS:
        raise MechanicError("INVALID_LAYOUT", input=a.to, allowed=list(scopes.LAYOUTS))
    entry = scopes.get(root, a.slug)
    if entry["layout"] == a.to:
        result.log("unchanged")
        return [], [], {"status": "unchanged"}

    moves = _plan(root, a.slug, a.to)
    conflicts = sorted(new for new in moves.values() if os.path.lexists(vault_io.resolve(root, new)))
    if conflicts:
        raise MechanicError("MOVE_CONFLICT", conflicts=conflicts)
    links = {o[:-3] if o.endswith(".md") else o: n[:-3] if n.endswith(".md") else n for o, n in moves.items()}
    today = datetime.date.today().isoformat()
    reg = vault_io.resolve(root, scopes.REGISTRY)
    reg_text = scopes.read(root)

    undo, written = [], []
    try:
        with Transaction() as t:
            try:
                if a.to == "folder":
                    written += scopes.scaffold(t, root, a.slug, today)
                for old, new in moves.items():
                    src, dst = vault_io.resolve(root, old), vault_io.resolve(root, new)
                    text = _read(src) if old.endswith(".md") else None
                    if text is None:
                        t.mkdir(os.path.dirname(dst))
                        os.rename(src, dst)
                        undo.append(("rename", dst, src))
                    else:
                        out = _rewrite(text, links)
                        if a.to == "tag":
                            out = frontmatter.set_key(out, "scope", a.slug)
                        t.mkdir(os.path.dirname(dst))
                        t.write(dst, out)
                        os.unlink(src)
                        undo.append(("restore", src, text))
                    written.append(new)
                for rel in _files(root, "."):
                    if rel in moves or not rel.endswith(".md"):
                        continue
                    path = vault_io.resolve(root, rel)
                    text = _read(path)
                    out = _rewrite(text, links) if text is not None else None
                    if out is not None and out != text:
                        atomic_write(path, out)
                        undo.append(("restore", path, text))
                        written.append(rel)
                atomic_write(reg, scopes.set_layout(reg_text, a.slug, a.to))
                undo.append(("restore", reg, reg_text))
                written.append(scopes.REGISTRY)
            except BaseException:
                for kind, x, y in reversed(undo):
                    try:
                        if kind == "rename":
                            os.rename(x, y)
                        else:
                            os.makedirs(os.path.dirname(x), exist_ok=True)
                            atomic_write(x, y)
                    except OSError:
                        pass
                raise
    except OSError as e:
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    for old in moves:
        d = os.path.dirname(vault_io.resolve(root, old))
        while d != root and os.path.isdir(d) and os.path.basename(d) not in scopes.CONTENT_PILLARS and not os.listdir(d):
            os.rmdir(d)
            d = os.path.dirname(d)
    return written, [], {"moved": len(moves)}


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
