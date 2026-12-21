"""Fetch source declaration and installed reader selection."""
import json
import os
import re

from . import integrations, vault_io
from .connector import ConnectorError
from .result import MechanicError

PLAYBOOKS = "anatomy/playbooks"
PLUGINS = "anatomy/plugins.md"
SKILLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FENCE = re.compile(r"^```ya?ml[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)
_TOP = re.compile(r'^(?:("(?:[^"\\\n]|\\.)*")|(https?://\S+?)):[ \t]*$')
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_KV = re.compile(r"^[ \t]+([a-z_][a-z0-9_-]*):[ \t]*(.*?)[ \t]*$")


def _scalar(v):
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"" else v


def _entries(text, strict=False):
    """-> [(url|None, fields|None)]; fields None = malformed."""
    out = []
    for m in _FENCE.finditer(text):
        cur = None
        for line in m.group(1).splitlines():
            if not line.strip():
                continue
            top = _TOP.match(line)
            kv = _KV.match(line)
            if top:
                try:
                    cur = [json.loads(top.group(1)) if top.group(1) else top.group(2), {}]
                except ValueError:
                    cur = [None, None]
                out.append(cur)
            elif kv and cur and cur[1] is not None:
                key, value = kv.groups()
                if strict and key in cur[1]:
                    cur[1] = None
                else:
                    cur[1][key] = _scalar(value)
            elif cur and cur[1] is not None:
                cur[1] = None
            elif not cur:
                cur = [None, None]
                out.append(cur)
    return [tuple(e) for e in out]


def resolve_profile(root, entry):
    """Called only for a `provider:` entry without `profile:`: explicit > folder note `connectors:` walking up from the entry's `target` (else its pillar) > preferences > MechanicError("PROFILE_UNRESOLVED")."""
    try:
        return integrations.resolve_profile(root, entry.get("target") or entry["pillar"], entry["provider"])
    except ConnectorError:
        raise MechanicError("PROFILE_UNRESOLVED", provider=entry["provider"])


def _registered(root):
    """Slug names of the rows of `anatomy/plugins.md`."""
    try:
        with open(vault_io.resolve(root, PLUGINS), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    names = [l.strip().strip("|").split("|")[0].strip() for l in lines if l.lstrip().startswith("|")]
    return [n for n in names if _SLUG.fullmatch(n)]


def _install_paths(env):
    """name -> [installPath] from `$HOME/.claude/plugins/installed_plugins.json`; missing/malformed -> {}."""
    try:
        with open(os.path.join(env.get("HOME") or "", ".claude", "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            plugins = json.load(f)["plugins"]
        found = {}
        for key, entries in plugins.items():
            paths = [e["installPath"] for e in entries if isinstance(e, dict) and isinstance(e.get("installPath"), str) and os.path.isabs(e["installPath"])]
            found.setdefault(key.partition("@")[0], []).extend(paths)
        return found
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _plugin_dirs(root, env, skills=SKILLS, only=None):
    """`skills/` of every plugin registered in `anatomy/plugins.md` and installed (marketplace installPath, else repo `plugins/<name>`)."""
    names = [n for n in _registered(root) if only is None or n == only]
    installs = _install_paths(env) if names else {}
    dirs = []
    for n in names:
        for base in installs.get(n, []) + [os.path.join(skills, "..", "..", n)]:
            d = os.path.realpath(os.path.join(base, "skills"))
            if os.path.isdir(d):
                dirs.append(d)
                break
    return dirs


def _script(name, root, env, skills=SKILLS):
    explicit = [d for d in env.get("GILBERTO_UTILITY_PATH", "").split(os.pathsep) if d]
    for d in explicit + _plugin_dirs(root, env, skills) + [skills]:
        path = os.path.realpath(os.path.join(d, name, "script.py"))
        if os.path.isfile(path) and (d in explicit or d == skills or path.startswith(d + os.sep)):
            return path


def exact_source(root, selector):
    """Select exactly one declared source ID in one named contributor, never provider-wide."""
    p, c, key = (selector[k] for k in ("pillar", "contributor", "source_id"))
    rel = f"{PLAYBOOKS}/{p}/sources/{c}.md"
    if not all(isinstance(v, str) and _SLUG.fullmatch(v) for v in (p, c, key)):
        raise MechanicError("INVALID_EXTERNAL_SOURCE")
    try:
        with open(vault_io.resolve(root, rel), encoding="utf-8") as f:
            text = f.read(512 * 1024 + 1)
    except FileNotFoundError:
        raise MechanicError("EXTERNAL_SOURCE_MISSING") from None
    except (OSError, ValueError, RecursionError, MechanicError):
        raise MechanicError("INVALID_EXTERNAL_SOURCE") from None
    if len(text) > 512 * 1024:
        raise MechanicError("INVALID_EXTERNAL_SOURCE")
    entries = _entries(text, strict=True)
    if any(fields is None for _, fields in entries):
        raise MechanicError("INVALID_EXTERNAL_SOURCE")
    matches = [(u, f) for u, f in entries if f.get("source_id") == key]
    if len(matches) != 1:
        raise MechanicError("AMBIGUOUS_EXTERNAL_SOURCE" if matches else "EXTERNAL_SOURCE_MISSING")
    url, fields = matches[0]
    return {**fields, "pillar": p, "contributor": c, "url": url, "file": rel}


def registered_slack_reader(root, env):
    """Only the fixed Slack utility of the registered connector; no custom path or fallback."""
    for d in _plugin_dirs(root, env, only="connector-slack"):
        path = os.path.realpath(os.path.join(d, "utility-slack-read", "script.py"))
        if os.path.isfile(path) and path.startswith(d + os.sep):
            return path
    raise MechanicError("EXTERNAL_READER_MISSING")
