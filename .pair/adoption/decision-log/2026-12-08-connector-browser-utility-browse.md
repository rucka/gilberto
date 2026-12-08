# ADL — connector-browser `utility-browse`: agent-browser default, BrowserOS opt-in

**Date:** 2026-12-08
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `plugins/connector-browser/skills/{_browser,utility-browse}` (#157)

## Context

SPA and login pages return nothing to `utility-download-html`. Two browser backends exist; ADR-0003 packaging lists no browser family.

## Decision

- **Default = `agent-browser`**: scriptable CLI, isolated headless session, no user profile needed, so it works unattended. **`browseros` = authenticated opt-in** (the user's own logged-in browser), reached over MCP only (AGPL-3.0, never linked or bundled), chosen by `--needs-login` or an `auth-required` (HTTP 401/403) result.
- **Selection** is a pure function (`select_backend`): `download-html` → `agent-browser` on `NO_CONTENT`; either → `browseros` on `auth-required`; no silent downgrade from `browseros`; a bot wall is `provider` `blocked`, never escalated.
- **Reuse of #73**: subprocess to core `utility-download-html` (its `_extract`/`_fetch` are private) in a private temp vault; this skill owns slug, idempotency and the `fetched-by` frontmatter key.
- **Pin**: `agent-browser` is an npm CLI, pinned in `plugins/connector-browser/npm-requirements.txt` (0.45.0); CLI surface verified against 0.45.0 (`open`/`read`/`close` with `--session` and `--json`, `open` → `data.title`, `read` → `data.content`).
- **Configured** = installed at the pin (or MCP reachable with discovered tools) and recorded in `anatomy/preferences.md > ## Integrations` (`- <backend>: <pin|endpoint>`); setup is interactive-only with a confirm per install/write, unattended returns `<backend>-not-configured` + hint.
- **BrowserOS** endpoint `http://127.0.0.1:9200/mcp` (`BROWSEROS_MCP_URL`, loopback only); tool names discovered via `tools/list`, not hard-coded. Unverified against a live BrowserOS: external — pending live verification.
- **SSRF**: public-address check before launching and on the final URL after render (`browseros`: only URLs its MCP navigate result reports as `url`/`finalUrl`/`currentUrl`; none reported = not rechecked); a browser may still contact a private host while rendering a hostile redirect before the check.
- `connector-browser` added to ADR-0003 packaging.

## References

- [ADR-0003](../tech/adr/0003-connector-plugins.md) · [connector-contract-resolution](2026-11-02-connector-contract-resolution.md) · [vault-mechanics-contracts](2026-10-29-vault-mechanics-contracts.md)
