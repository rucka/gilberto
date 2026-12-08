import os
import re

from . import frontmatter, vault_io
from .result import MechanicError

REGISTRY = "anatomy/scopes.md"
CONTENT_PILLARS = ("projects", "intelligence", "journal")
PILLARS = CONTENT_PILLARS + ("_ingest",)
LAYOUTS = ("folder", "tag")
STORAGE = ("reference", "copy")
HEADER = "| Scope | Layout | Private | Storage mode | Accounts |\n| ----- | ------ | ------- | ------------ | -------- |\n"


def _cells(line):
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def parse(text):
    """-> [{scope, layout, private, storage, accounts[]}] from the registry table (header+separator skipped)."""
    rows = [l for l in text.split("\n") if l.startswith("|")][2:]
    out = []
    for l in rows:
        c = (_cells(l) + [""] * 5)[:5]
        if c[0]:
            out.append({"scope": c[0], "layout": c[1], "private": c[2], "storage": c[3], "accounts": [a.strip() for a in c[4].split(",") if a.strip()]})
    return out


def read(root):
    """Registry text; "" when the vault has none (root-only behaviour)."""
    try:
        with open(vault_io.resolve(root, REGISTRY), encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def registry(root):
    return parse(read(root))


def get(root, scope):
    for r in registry(root):
        if r["scope"] == scope:
            return r
    raise MechanicError("SCOPE_NOT_FOUND", scope=scope)


def resolve(root, pillar, scope=None):
    """Directory of `pillar` for `scope`: root pillar (no scope, or layout tag) or scopes/<scope>/<pillar> (layout folder)."""
    if pillar not in PILLARS:
        raise MechanicError("INVALID_PILLAR", pillar=pillar)
    if scope is None or get(root, scope)["layout"] != "folder":
        return vault_io.resolve(root, pillar)
    return vault_io.resolve(root, f"scopes/{scope}/{pillar}")


def _table(text):
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if l.startswith("|")), None)
    if start is None:
        return lines, None, None
    end = start
    while end + 1 < len(lines) and lines[end + 1].startswith("|"):
        end += 1
    return lines, start, end


def row(slug, layout, private, storage, accounts):
    return f"| {slug} | {layout} | {'yes' if private else 'no'} | {storage} | {', '.join(accounts)} |"


def _eol(text):
    return "\r\n" if "\r\n" in text else "\n"


def append_row(text, line):
    nl = _eol(text)
    lines, _, end = _table(text.replace("\r\n", "\n"))
    if end is None:
        sep = "" if text.endswith("\n\n") or not text else ("\n" if text.endswith("\n") else "\n\n")
        return f"{text}{sep}{HEADER}{line}\n".replace("\r\n", "\n").replace("\n", nl)
    lines.insert(end + 1, line)
    return nl.join(lines)


def set_layout(text, slug, layout):
    nl = _eol(text)
    lines, start, end = _table(text.replace("\r\n", "\n"))
    for i in range(start + 2, end + 1):
        c = _cells(lines[i])
        if c[0] == slug:
            c[1] = layout
            lines[i] = "| " + " | ".join(c) + " |"
            return nl.join(lines)
    raise MechanicError("SCOPE_NOT_FOUND", scope=slug)


def scaffold(t, root, slug, today):
    """Create scopes/<slug>/{<slug>.md, pillars...} through transaction `t`; existing entries are kept. -> written rel paths."""
    written = []
    base = f"scopes/{slug}"
    for p in PILLARS:
        d = vault_io.resolve(root, f"{base}/{p}")
        if not os.path.isdir(d):
            t.mkdir(d)
            written.append(f"{base}/{p}")
    note = vault_io.resolve(root, f"{base}/{slug}.md")
    if not os.path.exists(note):
        fm = {"type": "pillar-scope", "topics": [], "created": today, "updated": today}
        t.write(note, frontmatter.dump(fm, f"\n# {slug.replace('-', ' ').title()}\n"))
        written.append(f"{base}/{slug}.md")
    return written
