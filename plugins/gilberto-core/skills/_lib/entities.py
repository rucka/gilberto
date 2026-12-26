"""Vault contacts, profile and project rollups. Keep process entry points thin."""

import datetime
import json
import os
import sys
from collections import Counter
from pathlib import Path

from . import anatomy_io, frontmatter, intelligence, managed_block, result, validate, vault_io
from .atomic_write import Transaction
from .result import MechanicError

TYPES = {"people": "person", "companies": "company"}
CONTEXT = ("<!-- gilberto:context -->", "<!-- /gilberto:context -->")


def _path(root, rel):
    path = Path(root) / rel
    if Path(vault_io.resolve(root, rel)) != path:
        raise MechanicError("INVALID_PATH", path=rel)
    return path


def _read(root, rel):
    path = _path(root, rel)
    try:
        with path.open(encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", path=rel)


def _link(rel):
    return {"path": rel, "link": f"[[{rel[:-3]}|{Path(rel).stem}]]"}


def _note(root, rel, text, type_):
    normalized = text.replace("\r\n", "\n")
    fm, body = frontmatter.parse(normalized)
    header = normalized[:len(normalized) - len(body)]
    # set_key edits a single line. Refuse ambiguous or multi-line fields.
    lines = [line for line in header.splitlines()[1:-1] if line.strip() and not line.startswith("#")]
    if (fm.get("type") != type_ or len(lines) != len(fm)
            or any(not anatomy_io.FIELD.fullmatch(line.partition(":")[0]) for line in lines)
            or any(marker in header for marker in (*CONTEXT, managed_block.START, managed_block.END))):
        raise MechanicError("INVALID_FRONTMATTER", path=rel)
    validate.frontmatter(root, fm)
    return fm, body


def _save(root, rel, old, new):
    if old == new:
        return [], [rel], _link(rel)
    path = _path(root, rel)
    with Transaction() as t:
        t.mkdir(str(path.parent))
        t.write(str(path), new)
    return [rel], [], _link(rel)


def _fields(raw):
    try:
        values = json.loads(raw)
    except ValueError:
        raise MechanicError("INVALID_FRONTMATTER")
    if not isinstance(values, dict) or any(m in json.dumps(values) for m in (*CONTEXT, managed_block.START, managed_block.END)):
        raise MechanicError("INVALID_FRONTMATTER")
    if any(
        not anatomy_io.FIELD.fullmatch(k) or k in ("created", "updated", "type", "level") for k in values
    ):
        raise MechanicError("INVALID_FRONTMATTER")
    return values


def _edit(root, rel, type_, op, fields, body):
    old = _read(root, rel)
    today = datetime.date.today().isoformat()
    if old is None:
        if op != "create":
            raise MechanicError("NOT_FOUND", path=rel)
        fm = {"type": type_, "topics": [], "created": today, "updated": today}
        text = frontmatter.dump(fm, f"\n# {Path(rel).stem}\n")
    else:
        fm, _ = _note(root, rel, old, type_)
        text = old
    validate.frontmatter(root, {**fm, **fields})
    for key, value in fields.items():
        if key not in fm or fm[key] != value:
            text = frontmatter.set_key(text, key, value)
    if body is not None:
        start, end = CONTEXT
        if start in body or end in body:
            raise MechanicError("INVALID_CONTEXT", path=rel)
        block = f"{start}\n{body}\n{end}"
        text = managed_block.merge(rel, text, block, today, old is None, start, end, "INVALID_CONTEXT") or text
    if old is not None and old != text:
        if op == "create":
            raise MechanicError("ALREADY_EXISTS", path=rel)
        text = frontmatter.set_key(text, "updated", today)
    return _save(root, rel, old, text)


def _contacts(root, kind):
    folder = _path(root, f"network/{kind}")
    if not folder.is_dir():
        return []
    contacts = []
    for path in sorted(folder.glob("*.md")):
        if validate.SLUG.fullmatch(path.stem):
            rel = f"network/{kind}/{path.name}"
            _note(root, rel, _read(root, rel), TYPES[kind])
            contacts.append(_link(rel))
    return contacts


def _contact(root, kind, args):
    if args.op == "list":
        return [], [], {"entities": _contacts(root, kind)}
    rel = f"network/{kind}/{validate.slug(args.slug)}.md"
    if args.op in ("create", "update"):
        return _edit(root, rel, TYPES[kind], args.op, _fields(args.frontmatter), args.body)
    old = _read(root, rel)
    if old is None:
        if args.op == "delete":
            return [], [rel]
        raise MechanicError("NOT_FOUND", path=rel)
    fm, body = _note(root, rel, old, TYPES[kind])
    if args.op == "read":
        return [], [], {**_link(rel), "frontmatter": fm, "body": body}
    if not args.confirm:
        raise MechanicError("CONFIRM_REQUIRED", path=rel)
    # Retain the complete note. Recreating a contact must never overwrite a prior snapshot.
    snapshot = f".trash/{rel}"
    n = 0
    while _path(root, snapshot).exists():
        n += 1
        snapshot = f".trash/{rel}.{n}"
    with Transaction() as t:
        dest = _path(root, snapshot)
        t.mkdir(str(dest.parent))
        os.rename(_path(root, rel), dest)
    return [rel], [], {"snapshot": snapshot}


def _index(root):
    sections = []
    for kind in TYPES:
        rows = "\n".join(f"- {c['link']}" for c in _contacts(root, kind)) or "_none_"
        sections.append(f"## {kind.title()}\n\n{rows}")
    rel = "network/_index.md"
    old = _read(root, rel)
    today = datetime.date.today().isoformat()
    text = old
    if text is None:
        text = frontmatter.dump({"type": "network-index", "topics": [], "created": today, "updated": today}, "\n# Network\n")
    else:
        _note(root, rel, text, "network-index")
    block = "\n".join([managed_block.START, "\n\n".join(sections), managed_block.END])
    new = managed_block.merge(rel, text, block, today, old is None)
    return _save(root, rel, old, new or text)


def _projects(root):
    projects = []
    base = _path(root, "projects")
    for sub in [*intelligence.dirs(base), intelligence.UNCATEGORIZED]:
        folder = _path(root, f"projects/{sub}")
        if not folder.is_dir():
            continue
        for item in [sub, *intelligence.entities(folder, sub)]:
            if not validate.SLUG.fullmatch(item):
                continue
            rel = f"projects/{sub}/{intelligence.target(item)}.md"
            text = _read(root, rel)
            if text is None:
                continue
            fm, _ = frontmatter.parse(text.replace("\r\n", "\n"))
            status = fm.get("status")
            if not status and item == sub:
                continue  # collection note
            if status and not isinstance(status, str):
                raise MechanicError("INVALID_FRONTMATTER", path=rel)
            projects.append({**_link(rel), "status": status or "unspecified"})
    return [], [], {"projects": projects, "counts": dict(Counter(p["status"] for p in projects))}


def _edit_args(p):
    p.add_argument("--frontmatter", default="{}")
    p.add_argument("--body")


def _run(name, argv, env):
    root = vault_io.vault_root(env)
    validate.pillar(root, name.split("-")[0])
    _path(root, anatomy_io.ANATOMY)
    p = result.ArgParser(prog=f"gilberto-capability-{name}", allow_abbrev=False)
    if name in ("projects-status", "network-refresh-index"):
        p.parse_args(argv)
        return _projects(root) if name == "projects-status" else _index(root)
    if name == "network-level":
        p.add_argument("--kind", choices=TYPES, default="people")
        p.add_argument("--slug", required=True)
        p.add_argument("--level", required=True)
        a = p.parse_args(argv)
        if a.level not in anatomy_io.level_names(anatomy_io.read(root, anatomy_io.ANATOMY)):
            raise MechanicError("UNKNOWN_LEVEL", level=a.level)
        rel = f"network/{a.kind}/{validate.slug(a.slug)}.md"
        return _edit(root, rel, TYPES[a.kind], "update", {"level": a.level}, None)
    if name == "me-update":
        _edit_args(p)
        a = p.parse_args(argv)
        if a.body is None and a.frontmatter == "{}":
            raise MechanicError("INVALID_ARGS")
        return _edit(root, "me/me.md", "me-index", "update", _fields(a.frontmatter), a.body)
    verbs = p.add_subparsers(dest="op", required=True)
    verbs.add_parser("list")
    for op in ["create", "read", "update", "delete"]:
        sub = verbs.add_parser(op, allow_abbrev=False)
        sub.add_argument("--slug", required=True)
        if op in ("create", "update"):
            _edit_args(sub)
        if op == "delete":
            sub.add_argument("--confirm", action="store_true")
    a = p.parse_args(argv)
    if a.op == "update" and a.body is None and a.frontmatter == "{}":
        raise MechanicError("INVALID_ARGS")
    return _contact(root, name.removeprefix("network-"), a)


def main(name, argv=None, env=None):
    def run(args, environ):
        try:
            return _run(name, args, environ)
        except OSError as exc:
            raise MechanicError("IO_ERROR", errno=exc.errno)
    return result.run(run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
