---
name: utility-secrets-import
description: Restore connector secrets from an age passphrase-encrypted bundle made by utility-secrets-export, via _lib/secrets.set (keychain, else ~/.config fallback). Skips identical secrets, refuses conflicts unless --force, --profile restores one. Use on a new machine to migrate credentials without re-auth.
---

# utility-secrets-import

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --in=<bundle> [--profile=<provider>:<profile>] [--force]
```

- Decrypts and validates the whole bundle first; any failure writes nothing.
- Per entry: absent → `set` (`imported`); identical → `skipped` (idempotent); different → conflict. Conflicts are planned before any write: one conflict without `--force` → `CONFLICT` with `conflicts:[names]`, nothing written. Re-run with `--force` (overwrites, `overwritten`) or `--profile` to restore one.
- `--profile <provider>:<profile>`: only that entry; other stored secrets untouched.
- Backend: `_lib/secrets.set`: OS keychain, else `~/.config/gilberto/secrets/<provider>/<profile>.env` (`0600`).
- Passphrase: `GILBERTO_BUNDLE_PASSPHRASE`, else TTY prompt. Never argv (any extra argument → `INVALID_ARGS`, value not echoed), never piped stdin, never logged.
- stdout `{status:"ok", imported, overwritten, skipped}` (names only, values never printed).
- Errors (exit 1, `{status:"error", errors:[{code}]}`), nothing written:
  - `BUNDLE_DECRYPT_FAILED` (wrong passphrase, corrupt or truncated), `BUNDLE_INVALID`, `BUNDLE_VERSION_UNSUPPORTED`, `BUNDLE_UNREADABLE`.
  - `PROFILE_NOT_IN_BUNDLE`, `CONFLICT`, `PASSPHRASE_REQUIRED`, `INVALID_ARGS`.
  - `auth` (existing fallback file looser than `0600`).
