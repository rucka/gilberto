# ADL — secrets bundle: pyrage passphrase, all-or-nothing import, keychain enumeration via integrations

**Date:** 2026-12-08
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `plugins/gilberto-core/skills/{_lib/secrets.py,_lib/bundle.py,utility-secrets-export,utility-secrets-import}` (#62)

## Context

ADR-0003 fixes the migration path (age-encrypted bundle, passphrase, never in the vault). The binding, enumeration and conflict semantics were open.

## Decision

- **Crypto**: `pyrage` (Rust `rage` binding, abi3 wheels), `passphrase.encrypt/decrypt` = age scrypt recipient. Pinned `1.4.0` in `tools/skill-tests`, `>=1.4,<2` in `plugins/gilberto-core/requirements.txt`. No `age` CLI subprocess: the passphrase would need a TTY or a pipe to it.
- **Payload**: JSON `{version:1, entries:[{provider, profile, value}]}`, encrypted whole; `version` must be the int `1`, entries strictly validated (segments as `_lib/secrets`, no duplicates, no extra keys).
- **Enumeration** (`secrets.list(root)`): fallback files + keychain lookups only for profiles configured in `anatomy/integrations/` (keychains cannot be listed portably without dumping). Export reports names so a missing one is visible.
- **Vault guard**: realpath of `--out` (symlinks followed) vs realpath of `GILBERTO_ROOT`.
- **Import is all-or-nothing on conflict**: plan every entry first; one conflict without `--force` → `CONFLICT` listing names, nothing written. `--profile` restores a single entry.
- **Passphrase**: `GILBERTO_BUNDLE_PASSPHRASE` or TTY (`getpass`, confirmed on export); piped stdin refused. Unknown argv is rejected without echoing values.

## References

- [ADR-0003](../tech/adr/0003-connector-plugins.md)
