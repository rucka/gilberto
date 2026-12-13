import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import frontmatter, playbook, plugins, result, vault_io  # noqa: E402
from _lib.atomic_write import Transaction  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

START, END = "<!-- gilberto:briefing -->", "<!-- /gilberto:briefing -->"
SUFFIX = "-summarize"
MORNING = "morning-briefing"
# archetype -> days back from --date
WINDOW = {MORNING: 1, "weekly": 6, "pre-meeting": 29, "on-demand": 29}
QUERY_FLAG = {"pre-meeting": "meeting", "on-demand": "query"}


def _date(raw):
    try:
        if len(raw) != 10:
            raise ValueError
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"invalid date: {raw}")


def _note_rel(d):
    return f"journey/{d:%Y}/{d:%m}/{d.isoformat()}.md"


def _read(root, rel):
    try:
        with open(vault_io.resolve(root, rel), encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", path=rel)


def _span(text, rel):
    """-> (start, end) of the managed block, or None; unpaired/duplicate/inverted markers raise."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        if text.count(START) or text.count(END):
            raise MechanicError("INVALID_BRIEFING", path=rel)
        return None
    return text.index(START), text.index(END) + len(END)


def _steps(root, event):
    pb = playbook.resolve(root, "surface", event)
    if pb is None:
        raise MechanicError("PLAYBOOK_NOT_FOUND", event=event)
    steps = []
    for part in pb["parts"]:
        lists, _ = playbook._load(root, event, part["file"])
        for s in lists["dispatch_to"]:
            if not s.endswith(SUFFIX):
                raise MechanicError("INVALID_PLAYBOOK", file=part["file"], detail=f"dispatch_to entry must end with {SUFFIX}: {s}")
            if all(x["skill"] != s for x in steps):
                steps.append({"skill": s, "contributor": part["contributor"]})
    return steps


def _place(text, block):
    """Insert the block at the end of `## Briefing` (section appended when absent)."""
    eol = "\r\n" if "\r\n" in text else "\n"
    block = block.replace("\n", eol)
    m = re.search(r"^## Briefing[ \t]*\r?$", text, re.M)
    if not m:
        sep = "" if not text or text.endswith(eol * 2) else (eol if text.endswith("\n") else eol * 2)
        return f"{text}{sep}## Briefing{eol}{eol}{block}{eol}"
    nxt = re.compile(r"^## ", re.M).search(text, m.end())
    end = nxt.start() if nxt else len(text)
    stripped = text[:end].rstrip("\r\n")
    tail = text[len(stripped) : end] or eol
    if nxt and tail.count("\n") < 2:
        tail = eol * 2
    return f"{stripped}{eol}{eol}{block}{tail}{text[end:]}"


def _query(args):
    """-> the trimmed --meeting/--query of the archetype (None when it takes none); misuse raises INVALID_ARGS."""
    flag = QUERY_FLAG.get(args.archetype)
    for name in ("meeting", "query"):
        if getattr(args, name) is not None and name != flag:
            raise MechanicError("INVALID_ARGS", detail=f"--{name} not accepted by {args.archetype}")
    if flag is None:
        return None
    q = (getattr(args, flag) or "").strip()
    if not q:
        raise MechanicError("INVALID_ARGS", detail=f"--{flag} required and non-empty for {args.archetype}")
    return q


def _plan(args, env):
    root = vault_io.vault_root(env)
    arch = args.archetype
    query = _query(args)
    d = args.date or datetime.date.today()
    steps = _steps(root, arch)
    rel, skip = None, False
    if arch == MORNING:
        rel = _note_rel(d)
        text = _read(root, rel)
        if text is not None:
            sp = _span(text, rel)
            skip = bool(sp and text[sp[0] + len(START) : sp[1] - len(END)].strip()) and not args.force
    core = {s["skill"] for s in steps}
    routes = [] if skip else [r for r in plugins.routes(root, "surface") if r["skill"] not in core]
    out = {
        "status": "skipped (idempotent)" if skip else "ok",
        "archetype": arch,
        "date": d.isoformat(),
        "window": {"since": (d - datetime.timedelta(days=WINDOW[arch])).isoformat(), "until": d.isoformat()},
        "query": query,
        "note": rel,
        "steps": [] if skip else steps,
        "routes": routes,
    }
    print(json.dumps(out))
    return 0


def _body(path):
    try:
        with open(path, encoding="utf-8") as f:
            body = f.read().strip()
    except (OSError, UnicodeDecodeError) as e:
        raise MechanicError("INVALID_ARGS", detail=f"unreadable --body: {e}")
    if not body or START in body or END in body:
        raise MechanicError("INVALID_ARGS", detail="--body empty or contains briefing markers")
    return body.replace("\r\n", "\n")


def _write(args, env):
    root = vault_io.vault_root(env)
    rel = _note_rel(args.date)
    body = _body(args.body)
    text = _read(root, rel)
    if text is None:
        raise MechanicError("NOTE_NOT_FOUND", path=rel)
    sp = _span(text, rel)
    block = f"{START}\n{body}\n{END}"
    if sp:
        eol = "\r\n" if "\r\n" in text[sp[0] : sp[1]] else "\n"
        new = text[: sp[0]] + block.replace("\n", eol) + text[sp[1] :]
    else:
        new = _place(text, block)
    if new != text and new.startswith(("---\n", "---\r\n")):
        new = frontmatter.set_key(new, "updated", args.date.isoformat())
    if new == text:
        result.log("skipped (idempotent)")
        return [], [rel]
    try:
        with Transaction() as t:
            t.write(vault_io.resolve(root, rel), new)
    except OSError as e:
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    return [rel], []


def _parse(argv):
    parser = result.ArgParser(prog="gilberto-process-surface")
    sub = parser.add_subparsers(dest="cmd", required=True, parser_class=result.ArgParser)
    p = sub.add_parser("plan")
    p.add_argument("--archetype", choices=list(WINDOW), default=MORNING)
    p.add_argument("--date", type=_date, default=None)
    p.add_argument("--force", action="store_true")
    p.add_argument("--meeting", default=None)
    p.add_argument("--query", default=None)
    w = sub.add_parser("write")
    w.add_argument("--date", type=_date, required=True)
    w.add_argument("--body", required=True)
    return parser.parse_args(argv)


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    try:
        args = _parse(argv)
    except MechanicError as e:
        result.log(f"error: {e.code}")
        result.emit("error", errors=[e.as_dict()])
        return 1
    if args.cmd == "plan":
        try:
            return _plan(args, env)
        except MechanicError as e:
            result.log(f"error: {e.code}")
            result.emit("error", errors=[e.as_dict()])
            return 1
    return result.run(lambda _a, e: _write(args, e), argv, env)


if __name__ == "__main__":
    sys.exit(main())
