import datetime
import hashlib
import importlib.util
import os
import re
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import frontmatter, result, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction, atomic_write  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "intelligence"
UNCATEGORIZED = "_uncategorized"
START, END = "<!-- gilberto:index -->", "<!-- /gilberto:index -->"


def _forge_topic():
    spec = importlib.util.spec_from_file_location("mechanic_forge_topic", os.path.join(SKILLS, "mechanic-forge-topic", "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _dirs(path):
    """Visible slug-named subdirectory names, codepoint-sorted."""
    return sorted(e.name for e in os.scandir(path) if e.is_dir() and validate.SLUG.fullmatch(e.name))


def _entities(source_dir, source):
    """`<e>.md` or promoted `<e>/<e>.md`; hidden, non-.md and the source note `<s>/<s>.md` excluded."""
    found = set()
    for e in os.scandir(source_dir):
        if e.name.startswith("."):
            continue
        if e.is_file() and e.name.endswith(".md") and e.name != f"{source}.md":
            found.add(e.name[:-3])
        elif e.is_dir() and os.path.isfile(os.path.join(e.path, f"{e.name}.md")):
            found.add(e.name)
    return sorted(found)


def _scan(folder):
    """-> {source: [entity]} for one topic folder, sources with no entity omitted."""
    out = {}
    for s in _dirs(folder):
        ents = _entities(os.path.join(folder, s), s)
        if ents:
            out[s] = ents
    return out


def _link(path, label):
    return f"[[{PILLAR}/{path}|{label}]]"


def _wrap(body):
    return f"{START}\n{body}\n{END}"


def _topic_block(topic, sources):
    if not sources:
        return _wrap("_no entities_")
    parts = [f"### {s}\n\n" + "\n".join(f"- {_link(f'{topic}/{s}/{e}', e)}" for e in ents) for s, ents in sources.items()]
    return _wrap("\n\n".join(parts))


def _pillar_block(topics, uncategorized):
    rows = "\n".join(f"- {_link(f'{t}/{t}', t)} ({sum(map(len, s.values()))})" for t, s in topics.items()) or "_no topics_"
    body = f"## Topics\n\n{rows}"
    if uncategorized:
        links = "\n".join(f"- {_link(f'{UNCATEGORIZED}/{s}/{e}', e)}" for s, ents in uncategorized.items() for e in ents)
        body += f"\n\n## Uncategorized\n\n{links}"
    return _wrap(body)


def _merge(rel, text, new, today, created):
    """-> new note text, or None when the block is unchanged. Bytes outside the block keep their terminators."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        if text.count(START) or text.count(END):
            raise MechanicError("INVALID_INDEX", path=rel)
        if text.endswith("\n"):
            eol = "\r\n" if text.endswith("\r\n") else "\n"
        else:
            eol = "\r\n" if "\r\n" in text else "\n"
        sep = "" if not text or re.search(r"\n\r?\n\Z", text) else (eol if text.endswith("\n") else eol * 2)
        merged = f"{text}{sep}{new.replace(chr(10), eol)}{eol}"
    else:
        a, b = text.index(START), text.index(END) + len(END)
        if hashlib.sha256(text[a:b].replace("\r\n", "\n").encode()).digest() == hashlib.sha256(new.encode()).digest():
            return None
        eol = "\r\n" if text.startswith("\r\n", a + len(START)) else "\n"
        merged = text[:a] + new.replace("\n", eol) + text[b:]
    if not created and merged.startswith(("---\n", "---\r\n")):
        merged = frontmatter.set_key(merged, "updated", today)
    return merged


def _run(argv, env):
    result.ArgParser(prog="gilberto-capability-intelligence-refresh-index").parse_args(argv)
    root = vault_io.vault_root(env)
    validate.pillar(root, PILLAR)
    pillar = vault_io.resolve(root, PILLAR)
    today = datetime.date.today().isoformat()

    topics = {t: _scan(os.path.join(pillar, t)) for t in _dirs(pillar) if not t.startswith("_")}
    uncategorized = _scan(os.path.join(pillar, UNCATEGORIZED)) if os.path.isdir(os.path.join(pillar, UNCATEGORIZED)) else {}
    if uncategorized:
        result.log(f"indexing {PILLAR}/{UNCATEGORIZED}/")

    jobs = [(f"{PILLAR}/{PILLAR}.md", _pillar_block(topics, uncategorized), lambda: frontmatter.dump(
        {"type": f"{PILLAR}-index", "topics": [], "created": today, "updated": today}, f"\n# {PILLAR}\n"))]
    forge = None
    for t, sources in topics.items():
        if forge is None:
            forge = _forge_topic()
        jobs.append((f"{PILLAR}/{t}/{t}.md", _topic_block(t, sources), lambda t=t: forge._note(root, PILLAR, t, today)))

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
