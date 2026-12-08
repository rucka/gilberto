---
name: utility-secrets-export
description: Export every stored connector secret (keychain + ~/.config fallback) to one age passphrase-encrypted bundle outside the vault, mode 600, for machine migration. Use when the user moves gilberto to a new machine; pair with utility-secrets-import.
---

# utility-secrets-export

Run, never reimplement:

```bash
GILBERTO_ROOT=<vault> python3 "$(dirname "$0")/script.py" --out=<path> [--force]
```

- Enumerates `_lib/secrets.list(root)`: fallback files `~/.config/gilberto/secrets/<provider>/<profile>.env` + keychain entries `gilberto/<provider>/<profile>` for profiles configured in `anatomy/integrations/<provider>/<profile>.md` (flat `<provider>.md` = `default`). A keychain secret without an integration file is not discoverable: check the reported `entries`.
- Bundle: JSON `{version:1, entries:[{provider, profile, value}]}` encrypted whole with age scrypt (passphrase, `pyrage`); written atomically, mode `600`.
- Passphrase: `GILBERTO_BUNDLE_PASSPHRASE`, else TTY prompt (asked twice). Never argv (any extra argument → `INVALID_ARGS`, value not echoed), never piped stdin, never logged.
- stdout `{status:"ok", out, count, entries:["<provider>:<profile>"]}`. Values are never printed.
- Errors (exit 1, `{status:"error", errors:[{code}]}`), nothing written:
  - `VAULT_PATH_REFUSED`: `--out` realpath (symlinks followed, relative to cwd) is the vault or inside it. The vault is cloud-synced.
  - `OUT_EXISTS` (re-run with `--force`), `OUT_UNWRITABLE` (missing parent dir, a directory).
  - `NO_SECRETS`, `PASSPHRASE_REQUIRED` (no env, no TTY, empty), `PASSPHRASE_MISMATCH`, `INVALID_ARGS`, `INVALID_PATH` (`GILBERTO_ROOT` unset).
  - `auth` (fallback file looser than `0600`).
