import datetime
import importlib.util
import os
import re
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import frontmatter, result, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

START, END = "<!-- gilberto:day-links -->", "<!-- /gilberto:day-links -->"
EMPTY = "_no entities_"
PILLARS = tuple(p for p in validate.PILLARS if p != "journey")
LINK = re.compile(r"^- \[\[([^\]|]+)\|([^\]]*)\]\]$")


def _vault_new():
    spec = importlib.util.spec_from_file_location("mechanic_vault_new", os.path.join(SKILLS, "mechanic-vault-new", "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _date(raw, today):
    if raw is None:
        return today
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            raise ValueError(raw)
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise MechanicError("INVALID_ARGS", detail=f"invalid --date: {raw}")


def _is_structural(parts):
    """Pillar notes `<p>/<p>.md` and intelligence topic/source notes `<t>/<t>.md`, `<t>/<s>/<s>.md`."""
    stem = parts[-1][:-3]
    if len(parts) == 2:
        return stem == parts[0]
    return parts[0] == "intelligence" and len(parts) in (3, 4) and stem == parts[-2]


def _candidates(root):
    """-> sorted vault-relative paths of candidate entity notes."""
    found = []
    for pillar in PILLARS:
        base = os.path.join(root, pillar)
        for cur, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".") and (not d.startswith("_") or d == "_uncategorized")]
            for f in files:
                if f.startswith(".") or not f.endswith(".md"):
                    continue
                rel = os.path.relpath(os.path.join(cur, f), root).replace(os.sep, "/")
                if not _is_structural(rel.split("/")):
                    found.append(rel)
    return sorted(found)


def _entities(root, day):
    """-> {pillar: {path-no-ext: name}} of notes whose created/updated equals `day`."""
    out = {}
    for rel in _candidates(root):
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as f:
                text = f.read()
        except (UnicodeDecodeError, OSError):
            result.log(f"skipped entity {rel}: unreadable")
            continue
        fm, _ = frontmatter.parse(text)
        if not fm:
            if text.startswith("---"):
                result.log(f"skipped entity {rel}: unparseable frontmatter")
            continue
        t = str(fm.get("type", ""))
        if t.endswith("-index") or day not in (str(fm.get("created")), str(fm.get("updated"))):
            continue
        path = rel[:-3]
        out.setdefault(path.split("/")[0], {})[path] = os.path.basename(path)
    return out


def _existing(text, rel):
    """-> (span of the managed block or None, {pillar: {path: name}} already linked)."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        if text.count(START) or text.count(END):
            raise MechanicError("INVALID_INDEX", path=rel)
        return None, {}
    a, b = text.index(START), text.index(END) + len(END)
    links, pillar = {}, None
    for line in text[a:b].replace("\r\n", "\n").split("\n"):
        if line.startswith("### "):
            pillar = line[4:].strip()
        m = LINK.match(line)
        if m and pillar:
            links.setdefault(pillar, {})[m.group(1)] = m.group(2)
    return (a, b), links


def _block(links):
    parts = [f"### {p}\n\n" + "\n".join(f"- [[{path}|{links[p][path]}]]" for path in sorted(links[p])) for p in sorted(links) if links[p]]
    return f"{START}\n" + ("\n\n".join(parts) if parts else EMPTY) + f"\n{END}"


def _merge(text, rel, found, today):
    """-> new note text, or None when the block is unchanged."""
    span, old = _existing(text, rel)
    links = {p: dict(v) for p, v in old.items()}
    for p, ents in found.items():
        links.setdefault(p, {}).update(ents)
    block = _block(links)
    if span:
        a, b = span
        eol = "\r\n" if text.startswith("\r\n", a + len(START)) else "\n"
        if text[a:b].replace("\r\n", "\n") == block:
            return None
        merged = text[:a] + block.replace("\n", eol) + text[b:]
    else:
        eol = "\r\n" if "\r\n" in text else "\n"
        blk = block.replace("\n", eol)
        h = re.search(r"^## Links[ \t]*\r?$", text, re.M)
        nxt = re.compile(r"^## ", re.M).search(text, h.end()) if h else None
        at = nxt.start() if nxt else len(text)
        head, tail = text[:at], text[at:]
        if not h:
            head += ("" if not head or head.endswith(eol) else eol) + ("" if not head or re.search(r"\n\r?\n\Z", head) else eol) + f"## Links{eol}{eol}"
        sep = "" if not head or re.search(r"\n\r?\n\Z", head) else (eol if head.endswith("\n") else eol * 2)
        merged = f"{head}{sep}{blk}{eol}" + (eol + tail if tail else "")
    return frontmatter.set_key(merged, "updated", today.isoformat()) if merged.startswith(("---\n", "---\r\n")) else merged


def _run(argv, env):
    p = result.ArgParser(prog="gilberto-capability-journey-daily-link-day")
    p.add_argument("--date")
    a = p.parse_args(argv)
    today = datetime.date.today()
    day = _date(a.date, today).isoformat()
    root = vault_io.vault_root(env)
    validate.pillar(root, "journey")
    folder_rel = f"journey/{day[:4]}/{day[5:7]}"
    rel = f"{folder_rel}/{day}.md"
    path = vault_io.resolve(root, rel)

    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
        except UnicodeDecodeError:
            raise MechanicError("INVALID_ENCODING", path=rel)
    else:
        fm, body = _vault_new().render(root, "journey", "day", {}, today.isoformat())
        text = frontmatter.dump(fm, body)
    merged = _merge(text, rel, _entities(root, day), today)
    if merged is None:
        result.log("skipped (idempotent)")
        return [], [rel]

    written = []
    try:
        with Transaction() as t:
            t.mkdir(os.path.dirname(path))
            written += [os.path.relpath(d, root) for d in t.dirs]
            t.write(path, merged)
            written.append(rel)
    except OSError as e:
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    return written, []


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
