---
name: utility-browse
description: Fetch a JS-rendered or login-gated web page by URL and write it as clean Markdown to `$GILBERTO_ROOT/_ingest/<slug>.md` with canonical frontmatter plus `fetched-by`. Backend picked by need — static `download-html`, then `agent-browser` (default browser), `browseros` (authenticated opt-in). Idempotent, atomic; use when a source is an SPA or behind a login and the static fetch gets nothing.
---

# utility-browse

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --url=<http(s) url> [--backend=auto|download-html|agent-browser|browseros] [--needs-login] [--force]
python3 "$(dirname "$0")/script.py" --check [--backend=<b>]
python3 "$(dirname "$0")/script.py" --setup[=agent-browser|browseros]
```

Vault root: `$GILBERTO_ROOT`. Surface stdout JSON `{status, written, skipped, errors}` as-is (ADL vault-mechanics-contracts); prose on stderr. Needs core `_lib`: `$GILBERTO_CORE_SKILLS`, else the sibling `plugins/gilberto-core/skills`; absent → `provider`.

## Backends and selection

`select_backend(url, flags, prior_result)` (`_browser/select.py`, pure, no network):

| Request | Order |
| --- | --- |
| `auto` (default) | `download-html`; `NO_CONTENT` → `agent-browser`; `auth-required` (HTTP 401/403 from either) → `browseros` |
| `auto` + `--needs-login` | `browseros` only (skips both others) |
| `--backend=<b>` | that backend only, never a fallback; `--needs-login` needs `auto` or `browseros` (else `INVALID_ARGS`) |

- Never a silent downgrade: a failing `browseros` ends the run (MCP unreachable → `provider` `browseros-unavailable`). A bot wall (`Just a moment`, captcha, access denied on a short page) → `provider` `blocked`, nothing written, no escalation.
- `download-html`: the core `utility-download-html` run as a subprocess against a private temp vault; its output is re-written here with `fetched-by`. HTTP 401/403 → `auth`, 404/410 → `not-found`, 429 → `rate-limit`.
- `agent-browser` (default browser, unattended-safe): CLI `--session gilberto-browse-<id> --json open <url>` then `read`, session always closed; 45/30/10 s command timeouts.
- `browseros` (authenticated opt-in, AGPL: reached over MCP only, never linked): stdlib JSON-RPC over HTTP to `http://127.0.0.1:9200/mcp` (override `BROWSEROS_MCP_URL`, loopback only). Tools are discovered with `tools/list` (navigate = name `navigate|goto|open…` with a `url` arg; content = `markdown|content|text|read|snapshot`), never hard-coded; missing → `provider` `browseros-tool-missing`. Tool names are unverified against a live BrowserOS. No credentials are read or stored: the session is the user's own browser.
- Every backend: `validate_url` first, http(s) only, host must resolve to public addresses (also the final URL after redirects, checked after the page is rendered; `browseros`: only when the navigate result reports it as `url`/`finalUrl`/`currentUrl` — a BrowserOS that reports none cannot be rechecked, the page is whatever the user's own browser landed on); each backend under 120 s (`capability-fetch` kill).

## Output and contract

- `_ingest/<slug>.md` (slug = ASCII-folded title, else host+path; different source with the same slug → `-2`, `-3`): frontmatter `type` (`intelligence-source`), `topics` (`[]`), `source`, `title`, `created`, `updated`, `fetched-by` (`download-html|agent-browser|browseros`); body = Markdown.
- Existing output for the same `source` → `skipped (idempotent)`, no backend runs. `--force` rewrites (`created` and file name kept).
- Writes only inside `_ingest/`, atomically; `--setup` additionally edits `anatomy/preferences.md`.
- Errors (exit 1, nothing written, `errors[].code`): `not-found`, `auth`, `rate-limit`, `provider` (`reason`: `blocked`, `browseros-unavailable`, `browseros-tool-missing`, `timeout`, `<backend>-not-configured`, `setup-failed`, `smoke-failed`, …) per ADL connector-contract-resolution; plus mechanic codes `NO_CONTENT` (empty everywhere), `INVALID_URL`, `INVALID_ARGS`, `PATH_NOT_FOUND` (`_ingest/` missing), `INVALID_PATH`, `WRITE_FAILED`.

## Setup and check

- `--check` → `backends: {<b>: {configured, version, missing[]}}` for all backends (or `--backend`). `missing`: `binary`, `version:<pin>`, `preference`, `browseros-unavailable`, `tool:navigate|content`.
- Configured = installed at the pin (or MCP reachable with both tools) **and** recorded under `## Integrations` of `anatomy/preferences.md` (`- agent-browser: <pin>`, `- browseros: <endpoint>`).
- `--setup[=<b>]` (bare = `agent-browser`), interactive only (`GILBERTO_UNATTENDED` unset and a TTY): confirm each install (`npm install -g agent-browser@<pin>`, `agent-browser install`; BrowserOS is only guided), smoke call (local `data:` page / MCP discovery), confirm the preference write, persist. Any failure or decline leaves nothing persisted.
- Unattended (or non-TTY): never installs or writes; an unconfigured backend returns `provider` `<backend>-not-configured` + `hint` + `missing`. A fetch that reaches an unconfigured browser backend does the same (interactive: offers the setup first).
- A configured backend is used by `auto` with no re-install; re-running `--setup` is a no-op.

## Pin and upgrade

`agent-browser` is exact-pinned: `plugins/connector-browser/npm-requirements.txt` (`agent-browser@0.45.0`), mirrored by `PIN` in `_browser/agent_browser.py` (a test keeps them equal). Upgrade: bump both → `npm install -g agent-browser@<new>` → `pnpm --filter @gilberto/skill-tests test` → smoke one SPA page → `--setup` again (version mismatch reports `version:<pin>` until then).
