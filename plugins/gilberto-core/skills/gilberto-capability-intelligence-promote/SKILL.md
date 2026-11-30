---
name: gilberto-capability-intelligence-promote
description: Promote an intelligence entity `intelligence/<topic>/<source>/<entity>.md` to the folder entity `<entity>/<entity>.md` (folder-note pattern) via `mechanic-vault-promote`, then refresh the intelligence index so every link still resolves. Idempotent. Use when a topic grows and an entity needs its own folder.
---

# gilberto-capability-intelligence-promote

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --topic=<topic> --source=<source> --entity=<entity>
```

Vault root: `$GILBERTO_ROOT`. Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Slugs (topic, source, entity): `^[a-z0-9][a-z0-9-]{0,63}$` → else `INVALID_SLUG`; `_uncategorized` (any `_` slug) rejected — promote is for categorized, growing topics.
- Composes `mechanic-vault-promote --path=intelligence/<t>/<s>/<e>.md` (note moved to `<e>/<e>.md`, content unchanged except `updated`), then `gilberto-capability-intelligence-refresh-index`; `written`/`skipped` are the union of both.
- Promote errors propagate, no refresh: missing entity, or `--entity` equal to `--source` (the source note is not an entity) → `ENTITY_NOT_FOUND`; flat file and folder-note both exist → `CONFLICT`; write failure → `WRITE_FAILED` (rolled back).
- Already promoted: `already promoted`, no entity write; the index refresh still runs (`skipped (idempotent)` when unchanged).
- Refresh error after promote: promote kept (already atomic), error surfaced with the promote's `written`, exit 1; re-run heals the index.
- Promoted entities are indexed as `[[intelligence/<t>/<s>/<e>/<e>|<e>]]`; `gilberto-capability-intelligence-archive` treats `<e>/<e>.md` as the existing note.
- `_sources/` and other files untouched. Out of scope: backlink rewrite (path-qualified links to `intelligence/<t>/<s>/<e>` are not rewritten; bare `[[e]]` keep resolving), auto-trigger, collapse (`mechanic-vault-collapse` reverses a promotion).
