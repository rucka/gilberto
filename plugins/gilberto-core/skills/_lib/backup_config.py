"""Backup destinations in `anatomy/integrations/backup.md`: frontmatter (provider metadata, cadence) + a destinations table + the vault id. No secrets."""
import datetime
import os
import re
import uuid

from . import frontmatter, integrations, vault_io
from .atomic_write import atomic_write
from .result import MechanicError

REL = "anatomy/integrations/backup.md"
KINDS = ("local", "dropbox", "google", "internxt")
CLOUD = ("dropbox", "google", "internxt")
OPT_IN = "auto_write: [backup]"
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_ID = re.compile(r"Vault id: `([0-9a-f]{32})`")
_ROW = re.compile(r"^\|\s*([a-z0-9][a-z0-9-]*)\s*\|\s*(\w+)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*$")


def path(root):
    return vault_io.resolve(root, REL)


def _bad(reason, **x):
    return MechanicError("INVALID_DESTINATION", reason=reason, **x)


def reject_secret(*values, kind="dropbox"):
    """SECRET_IN_CONFIG when a raw value looks like a token; never echoes it. Run on user input before any normalization."""
    for v in values:
        if isinstance(v, str) and (integrations._SECRET_PREFIX.match(v) or (kind != "local" and integrations._SECRET_BLOB.fullmatch(v))):
            raise MechanicError("SECRET_IN_CONFIG")


def check_destination(d):
    """Normalized destination dict; INVALID_DESTINATION / SECRET_IN_CONFIG on bad kind, name, target or secret-looking value."""
    name, kind, target = d.get("name"), d.get("kind"), d.get("target")
    if kind not in KINDS:
        raise _bad("kind must be one of " + ", ".join(KINDS), kind=kind)
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise _bad("name must be a slug", name=name)
    if not isinstance(target, str) or not target or "|" in target or "\n" in target or "\r" in target:
        raise _bad("target must be a single-line value without |", name=name)
    if kind == "local":
        if not os.path.isabs(target):
            raise _bad("local target must be an absolute folder path", name=name)
    elif not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}(/[a-z0-9][a-z0-9-]{0,63})?", target):
        raise _bad("provider target is a profile name (optionally profile/folder), never a token", name=name)
    for v in (name, *([target] if kind == "local" else target.split("/"))):
        if integrations._SECRET_PREFIX.match(v) or (kind != "local" and integrations._SECRET_BLOB.fullmatch(v)):
            raise MechanicError("SECRET_IN_CONFIG", name=name)
    return {"name": name, "kind": kind, "target": target, "auto_write": bool(d.get("auto_write"))}


def load(root):
    """-> {vault_id, cadence, destinations:[{name,kind,target,auto_write}]}; empty when not configured."""
    p = path(root)
    empty = {"vault_id": None, "cadence": None, "destinations": []}
    if not os.path.isfile(p):
        return empty
    integrations.validate_integration(p)
    with open(p, encoding="utf-8") as f:
        fm, body = frontmatter.parse(f.read())
    m = _ID.search(body)
    dests = []
    for line in body.splitlines():
        r = _ROW.match(line)
        if r and r[1] != "name" and r[2] in KINDS:
            dests.append(check_destination({"name": r[1], "kind": r[2], "target": r[3], "auto_write": r[4] == OPT_IN}))
    return {"vault_id": m[1] if m else None, "cadence": fm.get("cadence"), "destinations": dests}


def save(root, cfg):
    today = datetime.date.today().isoformat()
    p = path(root)
    created = today
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            created = frontmatter.parse(f.read())[0].get("created", today)
    fm = {"type": "integration", "provider": "backup", "profile": "default"}
    if cfg.get("cadence"):
        fm["cadence"] = cfg["cadence"]
    fm.update(created=created, updated=today)
    rows = "\n".join(f"| {d['name']} | {d['kind']} | {d['target']} | {OPT_IN if d['auto_write'] else '-'} |" for d in cfg["destinations"])
    body = (
        "\n# Vault backup\n\nVault id: `" + cfg["vault_id"] + "`\n\n"
        "Credentials live outside the vault (keychain); this file holds references only.\n\n"
        "| name | kind | target | scheduled writes |\n| ---- | ---- | ------ | ---------------- |\n" + rows + "\n"
    )
    os.makedirs(os.path.dirname(p), exist_ok=True)
    atomic_write(p, frontmatter.dump(fm, body))
    integrations.validate_integration(p)


def new_vault_id():
    return uuid.uuid4().hex


def add(root, dest):
    """Add or replace the destination named `dest['name']`; creates the file and the vault id on first use."""
    d = check_destination(dest)
    cfg = load(root)
    cfg["vault_id"] = cfg["vault_id"] or new_vault_id()
    cfg["destinations"] = [x for x in cfg["destinations"] if x["name"] != d["name"]] + [d]
    save(root, cfg)
    return cfg


def pick(cfg, names=None):
    """Destinations named in `names` (all when empty); INVALID_DESTINATION on an unknown name or none configured."""
    if not cfg["destinations"]:
        raise _bad("no destination configured, run configure first")
    if not names:
        return cfg["destinations"]
    known = {d["name"]: d for d in cfg["destinations"]}
    for n in names:
        if n not in known:
            raise _bad("unknown destination", name=n, known=sorted(known))
    return [known[n] for n in names]
