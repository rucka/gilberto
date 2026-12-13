"""Plugin registry resolver: which enabled plugins route a universal process (`next`/`surface`/`reflect`) to a plugin process.

Registry (vault-relative): `anatomy/plugins.md`, a markdown table `Plugin | Version | Installed | Enabled | Routes`,
written by the CLI (`gilberto plugin *`; golden rows in tests/test_plugins.py mirror its output).
Legacy 3/4-column rows read as enabled (`Enabled != no`) with no routes. Routes cell: `<process>=<skill>(, <process>=<skill>)*`.

Delegation contract (single source): additive. The caller runs the core process first, then each route
of `routes(root, process)` in order; a route never replaces core. Resolver is generic: no entity `kind:` matching,
no skill-presence check (caller's concern). Malformed registry fails closed (`INVALID_REGISTRY`). Read-only.
"""
import os
import re

from . import vault_io
from .result import MechanicError

# Mirrors ROUTE_PROCESSES in apps/cli/src/commands/plugin/manifest.ts.
PROCESSES = ("next", "surface", "reflect")
FILE = "anatomy/plugins.md"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _parse_routes(plugin, cell):
    def bad(detail):
        return MechanicError("INVALID_REGISTRY", plugin=plugin, detail=detail)

    out = {}
    for part in (p.strip() for p in cell.split(",")) if cell else ():
        proc, eq, skill = part.partition("=")
        if not eq or not SLUG.fullmatch(skill):
            raise bad(f"invalid route {part!r}")
        if proc not in PROCESSES:
            raise bad(f"unknown process {proc!r}")
        if proc in out:
            raise bad(f"duplicate process {proc!r}")
        out[proc] = skill
    return out


def rows(root):
    """-> [{plugin, enabled, routes}] in file order; [] when the registry is missing."""
    path = vault_io.resolve(root, FILE)
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    out = []
    for line in lines:
        if not line.lstrip().startswith("|"):
            continue
        c = _cells(line)
        if re.fullmatch(r"-+", c[0]) or (c[0] == "Plugin" and c[2:3] == ["Installed"]):
            continue
        out.append({
            "plugin": c[0],
            "enabled": (c[3] if len(c) > 3 else "") != "no",
            "routes": _parse_routes(c[0], c[4] if len(c) > 4 else ""),
        })
    return out


def routes(root, process):
    """-> [{plugin, skill}] for every enabled plugin routing `process`, ordered by plugin name (byte order)."""
    if process not in PROCESSES:
        raise MechanicError("INVALID_PROCESS", process=process)
    found = [(r["plugin"], r["routes"][process]) for r in rows(root) if r["enabled"] and process in r["routes"]]
    found.sort(key=lambda t: os.fsencode(t[0]))
    return [{"plugin": p, "skill": s} for p, s in found]
