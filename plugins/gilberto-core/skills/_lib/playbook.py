"""Playbook resolver: merge `core.md` + plugin contributor files of one event into one effective playbook.

Layout (vault-relative): `anatomy/playbooks/<domain>/<event>/<contributor>.md`; `core.md` = gilberto-core base.
Merge order (single source — referenced by mechanic-forge-playbook SKILL.md and the website):
  1. legacy flat `<domain>/<event>.md` (contributor `core`), when present
  2. `<event>/core.md`
  3. every other `<event>/*.md` by byte-order filename (contributor = filename stem)
Dotfiles, non-`.md` entries and subdirectories are ignored. List fields (`triggers`, `dispatch_to`,
`silence_learned`) are concatenated in that order, duplicates dropped (first wins); a missing key is `[]`.
Shape checks only: skill-specific checks stay with the caller. Read-only.
"""
import os

from . import frontmatter, validate, vault_io
from .result import MechanicError

DOMAINS = ("ingest", "structure", "surface", "act", "reflect", "next")
LISTS = ("triggers", "dispatch_to", "silence_learned")
BASE = "anatomy/playbooks"


def _check(domain, event):
    if domain not in DOMAINS:
        raise MechanicError("INVALID_DOMAIN", domain=domain)
    validate.slug(event)


def files(root, domain, event):
    """-> [(contributor, vault-relative file)] in merge order."""
    _check(domain, event)
    base = f"{BASE}/{domain}"
    out = []
    if os.path.isfile(vault_io.resolve(root, f"{base}/{event}.md")):
        out.append(("core", f"{base}/{event}.md"))
    d = vault_io.resolve(root, f"{base}/{event}")
    if os.path.isdir(d):
        names = [n for n in os.listdir(d) if n.endswith(".md") and not n.startswith(".") and os.path.isfile(os.path.join(d, n))]
        names.sort(key=lambda n: (n != "core.md", os.fsencode(n)))
        out += [(n[:-3], f"{base}/{event}/{n}") for n in names]
    return out


def _load(root, event, rel):
    def bad(detail):
        return MechanicError("INVALID_PLAYBOOK", file=rel, detail=detail)

    try:
        with open(vault_io.resolve(root, rel), encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise bad(str(e))
    fm, body = frontmatter.parse(text)
    if not fm:
        raise bad("missing or invalid frontmatter")
    if fm.get("event") != event:
        raise bad(f"event must be {event!r}")
    lists = {}
    for k in LISTS:
        v = fm.get(k, [])
        if not isinstance(v, list):
            raise bad(f"{k} must be a list")
        if k == "dispatch_to" and not all(isinstance(s, str) for s in v):
            raise bad("dispatch_to must be a list of strings")
        if k != "dispatch_to" and not all(isinstance(s, (str, dict)) for s in v):
            raise bad(f"{k} must be a list of strings or objects")
        lists[k] = v
    if not all(isinstance(s, dict) for s in lists["silence_learned"]):
        raise bad("silence_learned must be a list of objects")
    if not all(isinstance(s, dict) for s in lists["triggers"]):
        raise bad("triggers must be a list of objects")
    return lists, body


def resolve(root, domain, event):
    """-> {event, triggers, dispatch_to, silence_learned, parts:[{contributor, file, body}]} | None."""
    found = files(root, domain, event)
    if not found:
        return None
    loaded = [(c, rel, *_load(root, event, rel)) for c, rel in found]  # validate all before returning
    out = {"event": event, **{k: [] for k in LISTS}, "parts": []}
    for contributor, rel, lists, body in loaded:
        for k in LISTS:
            for v in lists[k]:
                if v not in out[k]:
                    out[k].append(v)
        out["parts"].append({"contributor": contributor, "file": rel, "body": body})
    return out
