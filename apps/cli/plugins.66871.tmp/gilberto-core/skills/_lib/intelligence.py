import os

from _lib import validate

PILLAR = "intelligence"
UNCATEGORIZED = "_uncategorized"


def dirs(path):
    """Visible slug-named subdirectory names, codepoint-sorted."""
    return sorted(e.name for e in os.scandir(path) if e.is_dir() and validate.SLUG.fullmatch(e.name))


class Promoted(str):
    """Entity name whose note is the folder-note `<e>/<e>.md`: keyed and sorted as `<e>`, linked as `<e>/<e>`."""


def target(e):
    return f"{e}/{e}" if isinstance(e, Promoted) else str(e)


def entities(source_dir, source):
    """`<e>.md` or promoted `<e>/<e>.md` (flat wins); hidden, `_*`, non-.md and the source note `<s>/<s>.md` excluded."""
    found = {}
    for e in os.scandir(source_dir):
        if e.name.startswith((".", "_")):
            continue
        if e.is_file() and e.name.endswith(".md") and e.name != f"{source}.md":
            found[e.name[:-3]] = e.name[:-3]
        elif e.is_dir() and os.path.isfile(os.path.join(e.path, f"{e.name}.md")):
            found.setdefault(e.name, Promoted(e.name))
    return sorted(found.values())


def scan(folder):
    """-> {source: [entity]} for one topic folder, sources with no entity omitted."""
    out = {}
    for s in dirs(folder):
        ents = entities(os.path.join(folder, s), s)
        if ents:
            out[s] = ents
    return out
