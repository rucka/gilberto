import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import frontmatter, integrations, result, scopes, vault_io  # noqa: E402
from _lib.atomic_write import atomic_write  # noqa: E402
from _lib.connector import CODES, ConnectorError  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PLAYBOOKS = "anatomy/playbooks"
PLUGINS = "anatomy/plugins.md"
SKILLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTES = {"rss": "utility-fetch-rss", "atom": "utility-fetch-rss", "http": "utility-download-html"}
TIMEOUT = 120
_FENCE = re.compile(r"^```ya?ml[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)
_TOP = re.compile(r'^(?:("(?:[^"\\\n]|\\.)*")|(https?://\S+?)):[ \t]*$')
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_KV = re.compile(r"^[ \t]+([a-z_][a-z0-9_-]*):[ \t]*(.*?)[ \t]*$")


def _scalar(v):
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"" else v


def _entries(text):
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
                cur[1][kv.group(1)] = _scalar(kv.group(2))
            elif cur and cur[1] is not None:
                cur[1] = None
            elif not cur:
                cur = [None, None]
                out.append(cur)
    return [tuple(e) for e in out]


def load_sources(root, pillar=None, source=None):
    """-> (entries, errors) from anatomy/playbooks/*/sources/*.md; a malformed entry is an error, the rest load."""
    entries, errors = [], []
    base = vault_io.resolve(root, PLAYBOOKS)
    if not os.path.isdir(base):
        return entries, errors
    for p in sorted(os.listdir(base)):
        if pillar and p != pillar:
            continue
        folder = os.path.join(base, p, "sources")
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".md"):
                continue
            contributor = name[:-3]
            rel = f"{PLAYBOOKS}/{p}/sources/{name}"
            with open(vault_io.resolve(root, rel), encoding="utf-8") as f:
                text = f.read()
            for url, fields in _entries(text):
                if source and source not in (contributor, url):
                    continue
                if fields is None or not (fields.get("type") or fields.get("provider")):
                    errors.append({"code": "MALFORMED_ENTRY", "source": rel, "url": url})
                    continue
                entries.append({"pillar": p, "contributor": contributor, "url": url, "file": rel, **fields})
    return entries, errors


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


def _plugin_dirs(root, env):
    """`skills/` of every plugin registered in `anatomy/plugins.md` and installed (marketplace installPath, else repo `plugins/<name>`)."""
    names = _registered(root)
    installs = _install_paths(env) if names else {}
    dirs = []
    for n in names:
        for base in installs.get(n, []) + [os.path.join(SKILLS, "..", "..", n)]:
            d = os.path.realpath(os.path.join(base, "skills"))
            if os.path.isdir(d):
                dirs.append(d)
                break
    return dirs


def _script(name, root, env):
    explicit = [d for d in env.get("GILBERTO_UTILITY_PATH", "").split(os.pathsep) if d]
    for d in explicit + _plugin_dirs(root, env) + [SKILLS]:
        path = os.path.realpath(os.path.join(d, name, "script.py"))
        if os.path.isfile(path) and (d in explicit or d == SKILLS or path.startswith(d + os.sep)):
            return path


def _fallback(entry, integration):
    value = entry.get("fallback")
    if value is None and integration:
        with open(integration, encoding="utf-8") as f:
            value = frontmatter.parse(f.read())[0].get("fallback")
    return value


def _supports_scoped_markdown(path):
    try:
        with open(os.path.join(os.path.dirname(path), "SKILL.md"), encoding="utf-8") as f:
            metadata = frontmatter.parse(f.read())[0].get("metadata")
    except (OSError, UnicodeError):
        return False
    return isinstance(metadata, dict) and metadata.get("scoped-markdown") == "true"


def _run_utility(name, path, root, entry, env, profile):
    argv = [sys.executable, path] + ([f"--url={entry['url']}"] if entry.get("url") else []) + ([f"--window={entry['_window']}"] + ([f"--window-start={entry['_start']}", f"--window-end={entry['_end']}"] if entry.get("_start") else []) if entry.get("_window") else []) + ([f"--profile={profile}"] if profile else [])
    bad = lambda **x: MechanicError("UTILITY_ERROR", utility=name, **x)
    try:
        p = subprocess.run(argv, env={"GILBERTO_CORE_SKILLS": SKILLS, **os.environ, **env, "GILBERTO_ROOT": root}, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise bad(reason="utility timed out")
    except (OSError, ValueError):
        raise bad(reason="utility execution failed")
    try:
        out = json.loads(p.stdout)
    except ValueError:
        raise bad(exit=p.returncode, reason="stdout is not JSON")
    if p.returncode:
        errs = out.get("errors") if isinstance(out, dict) else None
        error = errs[0] if isinstance(errs, list) and errs and isinstance(errs[0], dict) else {}
        code = error.get("code")
        if entry.get("_scope") and code not in CODES and code != "WINDOW_UNSUPPORTED":
            code = "provider"
        failure = bad(exit=p.returncode, utility_code=code)
        if code == "auth" and isinstance(error.get("fix"), str):
            failure.extra["fix"] = error["fix"]
        raise failure
    items = out.get("items") if isinstance(out, dict) else None
    ok = isinstance(items, list) and all(isinstance(i, dict) and isinstance(i.get("id"), str) and (isinstance(i.get("markdown"), str) or isinstance(i.get("path"), str)) for i in items)
    if not ok:
        raise bad(reason="expected {items: [{id, markdown|path}]}")
    return items


def dispatch(root, entry, env):
    """Route by `provider:` else `type` -> ("items", [{id, markdown}]) | ("mcp", request) | ("manual", hint); typed MechanicError otherwise."""
    by_provider = bool(entry.get("provider"))
    key = entry["provider"] if by_provider else entry["type"]
    if not _SLUG.fullmatch(key):
        raise MechanicError("INVALID_PROVIDER" if by_provider else "INVALID_TYPE", **{"provider" if by_provider else "type": key})
    name = (not by_provider and ROUTES.get(key)) or f"utility-{key}-read"
    path = _script(name, root, env)
    profile, unresolved = entry.get("profile"), None
    if by_provider and not profile:
        try:
            profile = resolve_profile(root, entry)
        except MechanicError as e:
            unresolved = e
    integration = integrations.integration_path(root, key, profile)
    if profile:
        entry["profile"] = profile
    if not (path or integration or entry.get("fallback")):
        raise MechanicError("UNKNOWN_PROVIDER" if by_provider else "UNKNOWN_TYPE", **{"provider" if by_provider else "type": key})
    runner = integrations.resolve_runner(path, None if path else _fallback(entry, integration))
    if runner["kind"] == "script":
        if unresolved:
            raise unresolved
        binding = integrations.resolve_scope(root, key, profile) if profile and integration else None
        entry["_scope"] = binding["scope"] if binding else None
        if binding and not _supports_scoped_markdown(path):
            raise MechanicError("UTILITY_ERROR", utility=name, reason="install a scoped Markdown reader")
        items = _run_utility(name, path, root, entry, env, profile)
        for item in items:
            if binding:
                if "path" in item:
                    raise MechanicError("UTILITY_ERROR", utility=name, reason="scoped references require Markdown")
                item["id"] = f"{key}:{profile}:{binding['scope']}:{item['id']}"
                if binding["layout"] == "tag":
                    item["markdown"] = frontmatter.set_key(item["markdown"], "scope", binding["scope"])
            if (by_provider or binding) and "markdown" in item:
                item["markdown"] = frontmatter.set_key(item["markdown"], "source_profile", f"{key}:{profile}")
        return "items", items
    if runner["reason"] == "mcp-fallback":
        return "mcp", {"provider": key, "profile": profile, "url": entry.get("url"), "utility": name}
    return "manual", {"url": entry.get("url"), "utility": name, "hint": runner["hint"]}


def fetch_window(root, provider, profile, date, env, bounds=None):
    """Read-only bounded-day fetch -> [{id, markdown, url?}]; id = utility id + "@" + provider revision. No _ingest write, no state: the caller commits its own cursor."""
    entry = {"provider": provider, "pillar": "reflect", "_window": date, **({"_start": bounds[0], "_end": bounds[1]} if bounds else {}), **({"profile": profile} if profile else {})}
    try:
        kind, items = dispatch(root, entry, env)
    except MechanicError as e:
        if e.code == "UTILITY_ERROR" and e.extra.get("utility_code") == "WINDOW_UNSUPPORTED":
            raise MechanicError("WINDOW_UNSUPPORTED", provider=provider)
        raise
    if kind != "items":
        raise MechanicError("WINDOW_UNSUPPORTED", provider=provider)
    out = []
    for i in items:
        if "markdown" not in i:
            raise MechanicError("UTILITY_ERROR", reason="window items require markdown")
        rev = i.get("revision")
        item = {"id": f"{i['id']}@{rev}" if isinstance(rev, (str, int)) and not isinstance(rev, bool) else i["id"], "markdown": i["markdown"]}
        if isinstance(i.get("url"), str):
            item["url"] = i["url"]
        out.append(item)
    return out


def _window(a, env):
    if not a.provider or not _SLUG.fullmatch(a.provider) or (a.profile and not _SLUG.fullmatch(a.profile)):
        raise MechanicError("INVALID_ARGS", detail="--window needs --provider=<slug> [--profile=<slug>]")
    try:
        datetime.date.fromisoformat(a.window)
    except ValueError:
        raise MechanicError("INVALID_ARGS", detail="invalid --window date")
    bounds = None
    if a.window_start or a.window_end:
        try:
            pair = [datetime.datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ") for v in (a.window_start, a.window_end)]
        except (TypeError, ValueError):
            raise MechanicError("INVALID_ARGS", detail="--window-start/--window-end need UTC instants YYYY-MM-DDTHH:MM:SSZ")
        if pair[0] >= pair[1]:
            raise MechanicError("INVALID_ARGS", detail="--window-start must precede --window-end")
        bounds = (a.window_start, a.window_end)
    return fetch_window(vault_io.vault_root(env), a.provider, a.profile, a.window, env, bounds)


def _load_state(root, e):
    rel = f"{PLAYBOOKS}/{e['pillar']}/sources/{e['contributor']}/_state.json"
    path = vault_io.resolve(root, rel)
    if not os.path.exists(path):
        return rel, path, {}
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        if not isinstance(state, dict):
            raise ValueError("not an object")
    except ValueError as ex:
        raise MechanicError("STATE_CORRUPT", file=rel, error=str(ex))
    return rel, path, state


def _fetched(state, url):
    value = state.get(url, {})
    if not isinstance(value, dict):
        raise MechanicError("STATE_CORRUPT", url=url, error="entry is not an object")
    fetched = value.get("fetched", [])
    if not isinstance(fetched, list):
        raise MechanicError("STATE_CORRUPT", url=url, error="fetched is not a list")
    return fetched


def _write_items(root, e, items, state, written, skipped):
    fetched = _fetched(state, e["url"])
    directory = os.path.relpath(scopes.resolve(root, "_ingest", e["_scope"]), root)
    for item in items:
        digest = hashlib.sha1(f"{e['url']}\0{item['id']}".encode()).hexdigest()[:12]
        rel = item.get("path") or f"{directory}/{e['contributor']}-{digest}.md"
        if item["id"] in fetched and "path" not in item:
            # Scope moves leave _ingest files in their original layout.
            if e["_scope"] and not os.path.isfile(vault_io.resolve(root, rel)):
                prefix = f"scopes/{e['_scope']}/"
                previous = prefix + rel if directory == "_ingest" else rel.removeprefix(prefix)
                if os.path.isfile(vault_io.resolve(root, previous)):
                    rel = previous
            skipped.append({"path": rel, "reason": "already-fetched"})
            continue
        if "markdown" in item:
            path = vault_io.resolve(root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            atomic_write(path, item["markdown"])
        else:
            vault_io.resolve(root, rel)
        if item["id"] not in fetched:
            fetched.append(item["id"])
        state[e["url"]] = {"fetched": fetched}
        written.append(rel)


def _fetch_one(root, e, env, written, skipped):
    state_rel, state_path, state = _load_state(root, e)
    before = json.dumps(state, sort_keys=True)
    try:
        kind, payload = dispatch(root, e, env)
        if kind == "items":
            _write_items(root, e, payload, state, written, skipped)
        else:
            skipped.append({"source": e["file"], "url": e["url"], "reason": "mcp-fallback" if kind == "mcp" else "manual", **payload})
    finally:
        if json.dumps(state, sort_keys=True) != before:
            os.makedirs(os.path.dirname(state_path), exist_ok=True)
            atomic_write(state_path, json.dumps(state, indent=2, sort_keys=True) + "\n")


class _Window(Exception):
    def __init__(self, items):
        self.items = items


def _run(argv, env):
    p = result.ArgParser(prog="gilberto-capability-fetch")
    p.add_argument("--pillar")
    p.add_argument("--source")
    p.add_argument("--window")
    p.add_argument("--window-start")
    p.add_argument("--window-end")
    p.add_argument("--provider")
    p.add_argument("--profile")
    a = p.parse_args(argv)
    if a.window:
        raise _Window(_window(a, env))
    root = vault_io.vault_root(env)
    entries, errors = load_sources(root, a.pillar, a.source)
    written, skipped = [], []
    for e in entries:
        try:
            _fetch_one(root, e, env, written, skipped)
            continue
        except MechanicError as ex:
            error = ex.as_dict()
            if ex.code == "INVALID_INTEGRATION":
                error = {"code": ex.code, "reason": ex.extra["reason"]}
            elif ex.code == "INVALID_PROFILE":
                error = {"code": ex.code, "reason": "use a valid profile slug"}
        except OSError as ex:
            error = {"code": "WRITE_FAILED", "error": ex.strerror}
        if _SLUG.fullmatch(e.get("profile", "")):
            error["profile"] = e["profile"]
        errors.append({**error, "source": e["file"], "url": e["url"]})
    # Rejected URLs can contain credentials even when the utility redacts its own error.
    for error in errors:
        if re.search(r"[?#]|^[^/]+://[^/]*@", error.get("url") or ""):
            error["url"] = "[redacted]"
    return written, skipped, errors


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    try:
        written, skipped, errors = _run(argv, env)
    except _Window as w:
        result.emit("ok", items=w.items)
        return 0
    except MechanicError as e:
        result.log(f"error: {e.code}")
        result.emit("error", errors=[e.as_dict()])
        return 1
    status = ("error" if not (written or skipped) else "partial") if errors else "skipped" if skipped and not written else "ok"
    result.emit(status, written, skipped, errors)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
