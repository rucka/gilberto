import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import result, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

TASKS = "journey/tasks.md"
WINDOW = 7
LIMIT = 5
TODO = re.compile(r"^\s*- \[ \] (.+?)\s*$")
ITEM = re.compile(r"^- (.+?)\s*<!-- gilberto:evolve-item .*-->\s*$")
KEYED = re.compile(r"^(\S+) `([^`]+)`")
OPEN = ("  - [ ] accept", "  - [ ] reject")
EVOLVE = ("<!-- gilberto:evolve -->", "<!-- /gilberto:evolve -->")
PENDING = "pending confirmation:"


def _date(raw):
    try:
        if len(raw) != 10:
            raise ValueError
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"invalid date: {raw}")


def _limit(raw):
    n = int(raw)
    if n < 1:
        raise ValueError("limit must be >= 1")
    return n


def _lines(root, rel):
    try:
        with open(vault_io.resolve(root, rel), encoding="utf-8") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", path=rel)


def _tasks(root):
    for n, line in enumerate(_lines(root, TASKS), 1):
        m = TODO.match(line)
        if m:
            yield {"id": f"{TASKS}:{n}", "source": "task", "text": m[1], "score": 70 if m[1].startswith(PENDING) else 50}


def _day(root, d, today):
    rel = f"journey/{d:%Y}/{d:%m}/{d.isoformat()}.md"
    recency = WINDOW - (today - d).days
    inside = False
    lines = _lines(root, rel)
    for n, line in enumerate(lines, 1):
        if line.strip() in EVOLVE:
            inside = line.strip() == EVOLVE[0]
            continue
        if inside:
            m = ITEM.match(line)
            if m:
                k = KEYED.match(m[1])
                subs = []
                for s in lines[n:]:
                    if not s.startswith("  - "):
                        break
                    subs.append(s.rstrip())
                yield {"id": f"{rel}:{n}", "source": "review", "text": m[1], "score": 60 + recency, "ident": k.groups() if k else m[1], "open": tuple(subs) == OPEN}
        elif TODO.match(line):
            yield {"id": f"{rel}:{n}", "source": "journey", "text": TODO.match(line)[1], "score": 40 + recency}


def _rank(args, env):
    root = vault_io.vault_root(env)
    today = args.date or datetime.date.today()
    since = today - datetime.timedelta(days=WINDOW - 1)
    found = list(_tasks(root))
    seen = set()
    for i in range(WINDOW):  # newest first: first copy of (kind, key) wins, even when decided
        for o in _day(root, today - datetime.timedelta(days=i), today):
            if "ident" in o:
                if o["ident"] in seen:
                    continue
                seen.add(o["ident"])
                if not o["open"]:
                    continue
            found.append(o)
    found.sort(key=lambda o: (-o["score"], o["source"], o["id"]))
    options = [{"rank": i, **{k: o[k] for k in ("id", "source", "text", "score")}} for i, o in enumerate(found[: args.limit], 1)]
    print(json.dumps({"status": "ok", "date": today.isoformat(), "window": {"since": since.isoformat(), "until": today.isoformat()}, "options": options}))
    return 0


def _parse(argv):
    parser = result.ArgParser(prog="gilberto-process-next")
    sub = parser.add_subparsers(dest="cmd", required=True, parser_class=result.ArgParser)
    p = sub.add_parser("rank")
    p.add_argument("--date", type=_date, default=None)
    p.add_argument("--limit", type=_limit, default=LIMIT)
    return parser.parse_args(argv)


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    try:
        return _rank(_parse(argv), env)
    except MechanicError as e:
        result.log(f"error: {e.code}")
        result.emit("error", errors=[e.as_dict()])
        return 1


if __name__ == "__main__":
    sys.exit(main())
