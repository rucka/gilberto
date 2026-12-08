---
name: mechanic-scope-move
description: Switch a scope between `layout: tag` and `layout: folder` — moves its files between root pillars and `scopes/<scope>/`, rewrites path wikilinks and frontmatter `scope`, updates the registry. All-or-nothing; use when a scope's segregation needs to change.
---

# mechanic-scope-move

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --slug=<slug> --to=folder|tag
```

Vault root: `$GILBERTO_ROOT`. Surface the stdout JSON `{status, written, skipped, errors, moved}` as-is; prose is on stderr.

- `tag → folder`: `.md` files under root `projects|intelligence|journal` whose frontmatter `scope` is `<slug>` (or `[<slug>]`) move to `scopes/<slug>/<pillar>/<same relative path>`; a folder-note's `.<name>.json` sidecar travels along; scope skeleton created if missing. Multi-scope lists are not moved.
- `folder → tag`: every file under `scopes/<slug>/{projects,intelligence,journal}` moves back to the root pillar; `.md` files get frontmatter `scope: "<slug>"`. Folder-note and `_ingest` stay.
- Path-form wikilinks (`[[projects/x/x]]`, with `|alias`, `#heading`, `.md`, `![[…]]`) to moved files are rewritten vault-wide; basename links (`[[x]]`) are untouched.
- Registry layout cell updated last. Already at `--to` → `status: unchanged`, nothing written.
- Any target already existing → `MOVE_CONFLICT` (lists them), nothing moved. Other errors: `SCOPE_NOT_FOUND`, `INVALID_LAYOUT`, `REGISTRY_NOT_FOUND`, `INVALID_PATH`.
- All-or-nothing: failure or SIGINT restores every moved/edited file and removes created ones → `WRITE_FAILED`.
- No network, no CLI, nothing outside `$GILBERTO_ROOT`.
