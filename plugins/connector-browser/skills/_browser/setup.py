import os
import re
import sys

from _lib import integrations, vault_io
from _lib.atomic_write import atomic_write
from _lib.connector import ConnectorError
from _lib.result import MechanicError

from . import agent_browser, browseros, proc

PREFS = "anatomy/preferences.md"
SECTION = "## Integrations"
INSTALL = ("npm", "install", "-g", f"agent-browser@{agent_browser.PIN}")
INSTALL_BROWSERS = ("agent-browser", "install")
INSTALL_TIMEOUT = 600  # interactive setup only; never inside a fetch
GUIDE = {
    "agent-browser": f"run: utility-browse --setup=agent-browser (interactive), or: {' '.join(INSTALL)} && {' '.join(INSTALL_BROWSERS)}, then utility-browse --setup=agent-browser",
    "browseros": "install BrowserOS (browseros.com), enable its MCP server, then run: utility-browse --setup=browseros (interactive); override the endpoint with BROWSEROS_MCP_URL (loopback only)",
}
CONFIGURABLE = tuple(GUIDE)


def confirm(prompt):
    """Ask on stderr, read one line from stdin; anything but y/yes declines (tests replace this)."""
    print(f"{prompt} [y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def interactive(env):
    return not integrations.is_unattended(env) and sys.stdin.isatty()


def not_configured(backend, st):
    return ConnectorError("provider", reason=f"{backend}-not-configured", hint=GUIDE[backend], missing=st["missing"])


def _recorded(root, backend):
    return integrations._preferences(root, backend)


def status(backend, env, root, live=True):
    """-> {configured, version, missing[]}. `live=False` skips the BrowserOS MCP probe (a fetch must report unreachable, not unconfigured)."""
    missing, version = [], None
    if backend == "download-html":
        from . import CORE_SKILLS

        if not (CORE_SKILLS and os.path.isfile(os.path.join(CORE_SKILLS, "utility-download-html", "script.py"))):
            missing.append("utility-download-html")
    elif backend == "agent-browser":
        version = agent_browser.version()
        if version is None:
            missing.append("binary")
        elif version != agent_browser.PIN:
            missing.append(f"version:{agent_browser.PIN}")
        if _recorded(root, backend) != agent_browser.PIN:
            missing.append("preference")
    else:
        if live:
            try:
                version = str(browseros.connect(env)[0].info.get("version") or "") or None
            except ConnectorError as e:
                missing.append(str(e.extra.get("reason", "mcp")))
                missing += [f"tool:{m}" for m in e.extra.get("missing", [])]
        if not _recorded(root, backend):
            missing.append("preference")
    return {"configured": not missing, "version": version, "missing": missing}


def check(env, root, backends):
    return {b: status(b, env, root) for b in backends}


def persist(root, key, value):
    """Set `- key: value` under `## Integrations` of anatomy/preferences.md (created if absent), atomically; -> True when the file changed."""
    path = vault_io.resolve(root, PREFS)
    lines = open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else []
    line = f"- {key}: {value}"
    start = next((i for i, l in enumerate(lines) if l.strip() == SECTION), None)
    if start is None:
        lines += ([""] if lines and lines[-1].strip() else []) + [SECTION, line]
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        mine = re.compile(rf"[-*]?[ \t]*{re.escape(key)}:.*")
        for i in range(start + 1, end):
            if mine.fullmatch(lines[i].strip()):
                if lines[i] == line:
                    return False
                lines[i] = line
                break
        else:
            while end > start + 1 and not lines[end - 1].strip():
                end -= 1
            lines.insert(end, line)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, "\n".join(lines) + "\n")
    return True


def _install_agent_browser(st, env):
    if not any(m == "binary" or m.startswith("version:") for m in st["missing"]):
        return  # installed at the pin; only the preference is missing
    steps = (INSTALL, INSTALL_BROWSERS)
    if not confirm("Install agent-browser? Runs: " + " ; ".join(" ".join(s) for s in steps)):
        raise not_configured("agent-browser", st)
    for s in steps:
        code, _, err = proc.run(list(s), INSTALL_TIMEOUT, dict(env))
        if code:
            raise ConnectorError("provider", reason="setup-failed", command=" ".join(s), detail=err.strip()[-200:])


def setup(backend, env, root):
    """Interactive: confirm each install/config write, smoke-call, persist under `## Integrations`; nothing persisted on failure.
    Unattended: no change, `<backend>-not-configured` + hint. -> (status, changed paths)."""
    if backend not in CONFIGURABLE:
        raise MechanicError("INVALID_ARGS", detail=f"nothing to set up for {backend}")
    st = status(backend, env, root)
    if st["configured"]:
        return st, []
    if not interactive(env):
        raise not_configured(backend, st)
    if backend == "agent-browser":
        _install_agent_browser(st, env)
        agent_browser.smoke()
        value = agent_browser.PIN
    else:
        print(f"BrowserOS: {GUIDE['browseros']}", file=sys.stderr)
        if not confirm("Is BrowserOS running with its MCP server enabled? Probe now"):
            raise not_configured(backend, st)
        browseros.connect(env)
        value = browseros.endpoint(env)
    if not confirm(f"Write '{backend}: {value}' to {PREFS} ({SECTION})?"):
        raise not_configured(backend, st)
    changed = persist(root, backend, value)
    return status(backend, env, root), [PREFS] if changed else []


def ensure(backend, env, root):
    """Before a browser backend runs: configured -> go; interactive -> offer setup; unattended -> `<backend>-not-configured` + hint."""
    if backend not in CONFIGURABLE:
        return
    st = status(backend, env, root, live=False)
    if st["configured"]:
        return
    if not interactive(env):
        raise not_configured(backend, st)
    setup(backend, env, root)
