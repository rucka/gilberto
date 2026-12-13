---
name: mechanic-forge-scope
description: Register a scope in `anatomy/scopes.md` and, for `layout: folder`, create `scopes/<scope>/` (folder-note + pillars). Atomic, deterministic; use when a new context (work, venture) needs its own scope.
---

# mechanic-forge-scope

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --slug=<slug> --layout=folder|tag [--private] [--storage=reference|copy] [--accounts=a,b]
```

Vault root: `$GILBERTO_ROOT`. Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Row appended to the `anatomy/scopes.md` table (`Scope|Layout|Private|Storage mode|Accounts`), last write; defaults `private=no`, `storage=reference`. `private`/`storage` are recorded only.
- `folder`: also creates `scopes/<slug>/{<slug>.md,projects,intelligence,journal,_ingest}`; `tag`: registry row only.
- Slug `^[a-z0-9][a-z0-9-]{0,63}$` → else `INVALID_SLUG`; pillar names, `anatomy`, `scopes` → `RESERVED_NAME`; `INVALID_LAYOUT`, `INVALID_STORAGE`, `INVALID_ACCOUNTS` (no `|`, `,`, `\`); existing slug → `SCOPE_EXISTS`; no registry → `REGISTRY_NOT_FOUND`.
- Atomic (tmp + fsync + rename); failure or SIGINT rolls back → `WRITE_FAILED`. Errors exit 1, nothing written.
- Skills resolve scope paths with `_lib/scopes.resolve(root, pillar, scope)`, never by hand.
- No network, no CLI, nothing outside `$GILBERTO_ROOT`.
