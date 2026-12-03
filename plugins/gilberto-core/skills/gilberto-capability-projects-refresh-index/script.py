import datetime
import importlib.util
import os
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import frontmatter, result, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction, atomic_write  # noqa: E402
from _lib.intelligence import UNCATEGORIZED, dirs as _dirs, entities as _entities, target as _target  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "projects"


def _intelligence_refresh():
    spec = importlib.util.spec_from_file_location("capability_intelligence_refresh_index", os.path.join(SKILLS, "gilberto-capability-intelligence-refresh-index", "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ir = _intelligence_refresh()
START, END, _merge, _wrap = _ir.START, _ir.END, _ir._merge, _ir._wrap


def _link(path, label):
    return f"[[{PILLAR}/{path}|{label}]]"


def _note(name, today):
    return lambda: frontmatter.dump({"type": f"{PILLAR}-index", "created": today, "updated": today}, f"\n# {name}\n")


def _run(argv, env, prog="gilberto-capability-projects-refresh-index"):
    result.ArgParser(prog=prog).parse_args(argv)
    root = vault_io.vault_root(env)
    validate.pillar(root, PILLAR)
    pillar = vault_io.resolve(root, PILLAR)
    today = datetime.date.today().isoformat()

    subs = {s: _entities(os.path.join(pillar, s), s) for s in _dirs(pillar) if not s.startswith("_")}
    unc_dir = os.path.join(pillar, UNCATEGORIZED)
    uncategorized = _entities(unc_dir, UNCATEGORIZED) if os.path.isdir(unc_dir) else []
    if uncategorized:
        result.log(f"indexing {PILLAR}/{UNCATEGORIZED}/")

    rows = "\n".join(f"- {_link(f'{s}/{s}', s)} ({len(e)})" for s, e in subs.items()) or "_no subs_"
    body = f"## Subs\n\n{rows}"
    if uncategorized:
        body += "\n\n## Uncategorized\n\n" + "\n".join(f"- {_link(f'{UNCATEGORIZED}/{_target(e)}', e)}" for e in uncategorized)
    jobs = [(f"{PILLAR}/{PILLAR}.md", _wrap(body), lambda: frontmatter.dump(
        {"type": f"{PILLAR}-index", "topics": [], "created": today, "updated": today}, f"\n# {PILLAR}\n"))]
    for s, ents in subs.items():
        block = _wrap("\n".join(f"- {_link(f'{s}/{_target(e)}', e)}" for e in ents) or "_no entities_")
        jobs.append((f"{PILLAR}/{s}/{s}.md", block, _note(s, today)))

    plan, skipped = [], []
    for rel, new, make in jobs:
        path = vault_io.resolve(root, rel)
        exists = os.path.isfile(path)
        if exists:
            try:
                with open(path, encoding="utf-8", newline="") as f:
                    text = f.read()
            except UnicodeDecodeError:
                raise MechanicError("INVALID_ENCODING", path=rel)
        else:
            text = make()
        merged = _merge(rel, text, new, today, created=not exists)
        if merged is None:
            skipped.append(rel)
        else:
            plan.append((rel, path, exists, text, merged))

    written, restore = [], []
    try:
        with Transaction() as t:
            for rel, path, exists, old, merged in plan:
                t.mkdir(os.path.dirname(path))
                t.write(path, merged)
                if exists:
                    restore.append((path, old))
                written.append(rel)
    except OSError as e:
        for path, old in reversed(restore):
            try:
                atomic_write(path, old)
            except OSError:
                pass
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    if not written:
        result.log("skipped (idempotent)")
    return written, skipped


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
