import datetime
import importlib.util
import os
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import frontmatter, result, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction, atomic_write  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "intelligence"
UNCATEGORIZED = "_uncategorized"
START, END = "<!-- gilberto:state -->", "<!-- /gilberto:state -->"
KEY, DEFAULT = "topic-stale-days", 30


def _load(name, folder):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SKILLS, folder, "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _date(raw):
    try:
        if len(raw) != 10:
            raise ValueError
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"invalid date: {raw}")


def _dates(path, rel):
    """-> (created, updated) as date|None; unparseable logged."""
    try:
        with open(path, encoding="utf-8") as f:
            fm, _ = frontmatter.parse(f.read())
    except (OSError, UnicodeDecodeError):
        result.log(f"unreadable entity: {rel}")
        return None, None
    out = []
    for k in ("created", "updated"):
        v = fm.get(k)
        try:
            out.append(datetime.date.fromisoformat(v) if isinstance(v, str) and len(v) == 10 else None)
        except ValueError:
            out.append(None)
    if not any(out):
        result.log(f"no dates: {rel}")
    return tuple(out)


def _block(counts, last, stale):
    rows = "\n".join(f"- [[{PILLAR}/{t}/{t}|{t}]] ({a or 'never'})" for t, a in stale) or "_no stale topics_"
    body = (
        f"## State\n\n- Topics: {counts[0]}\n- Sources: {counts[1]}\n- Entities: {counts[2]}\n- Uncategorized: {counts[3]}\n"
        f"- Last ingest: {last or 'never'}\n\n### Stale topics\n\n{rows}"
    )
    return f"{START}\n{body}\n{END}"


def _run(argv, env):
    parser = result.ArgParser(prog="gilberto-capability-intelligence-refresh-state")
    parser.add_argument("--date", type=_date, default=None)
    args = parser.parse_args(argv)
    today = args.date or datetime.date.today()
    root = vault_io.vault_root(env)
    validate.pillar(root, PILLAR)
    pillar = vault_io.resolve(root, PILLAR)
    ri, sp = _load("capability_refresh_index", "gilberto-capability-intelligence-refresh-index"), _load("capability_split_index", "gilberto-capability-intelligence-split-index")
    days = sp.threshold(root, KEY, DEFAULT)

    created_all, activity = [], {}
    sources = entities = uncategorized = 0
    topics = [t for t in ri._dirs(pillar) if not t.startswith("_")]
    for folder in [*topics, UNCATEGORIZED]:
        base = os.path.join(pillar, folder)
        scanned = ri._scan(base) if os.path.isdir(base) else {}
        if folder == UNCATEGORIZED:
            uncategorized = sum(map(len, scanned.values()))
        else:
            sources += len(scanned)
            entities += sum(map(len, scanned.values()))
            activity[folder] = []
        for s, ents in scanned.items():
            for e in ents:
                rel = f"{PILLAR}/{folder}/{s}/{ri._target(e)}"
                created, updated = _dates(os.path.join(base, s, f"{ri._target(e)}.md"), rel)
                if created:
                    created_all.append(created)
                if folder != UNCATEGORIZED and (updated or created):
                    activity[folder].append(updated or created)
    cutoff = today - datetime.timedelta(days=days)
    stale = []
    for t in topics:
        last = max(activity[t], default=None)
        if last is None or last < cutoff:
            stale.append((t, last.isoformat() if last else None))
    last_ingest = max(created_all, default=None)
    last_ingest = last_ingest.isoformat() if last_ingest else None
    state = {
        "topics": len(topics), "sources": sources, "entities": entities, "uncategorized": uncategorized,
        "lastIngest": last_ingest or "never", "stale": [{"topic": t, "lastActivity": a or "never"} for t, a in stale],
    }

    rel = f"{PILLAR}/{PILLAR}.md"
    path = vault_io.resolve(root, rel)
    exists = os.path.isfile(path)
    iso = today.isoformat()
    if exists:
        try:
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
        except UnicodeDecodeError:
            raise MechanicError("INVALID_ENCODING", path=rel)
    else:
        text = frontmatter.dump({"type": f"{PILLAR}-index", "topics": [], "created": iso, "updated": iso}, f"\n# {PILLAR}\n")
    merged = ri._merge(rel, text, _block((len(topics), sources, entities, uncategorized), last_ingest, stale), iso, not exists, START, END, "INVALID_STATE")
    if merged is None:
        result.log("skipped (idempotent)")
        return [], [rel], {"state": state}
    try:
        with Transaction() as t:
            t.mkdir(os.path.dirname(path))
            t.write(path, merged)
    except OSError as e:
        if exists:
            try:
                atomic_write(path, text)
            except OSError:
                pass
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    return [rel], [], {"state": state}


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
