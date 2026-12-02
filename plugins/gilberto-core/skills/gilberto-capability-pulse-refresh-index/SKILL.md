---
name: gilberto-capability-pulse-refresh-index
description: Rebuild the folder-notes `pulse/pulse.md` (subs + counts, `Uncategorized`) and `pulse/<sub>/<sub>.md` (entities) as a deterministic managed block. Idempotent, user content outside the block untouched. Use after archiving or when the pulse index looks stale.
---

# gilberto-capability-pulse-refresh-index

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py"
```

Vault root: `$GILBERTO_ROOT`. No args: full rebuild. Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Notes: pillar `pulse/pulse.md`, per sub `pulse/<sub>/<sub>.md`. Missing → created with minimal frontmatter (`type: pulse-index`).
- Managed block between `<!-- gilberto:index -->` / `<!-- /gilberto:index -->`; absent → appended at end. Everything outside the block is byte-stable; on change only the block and `updated` change.
- Pillar block: `## Subs` → `- [[pulse/<sub>/<sub>|<sub>]] (<entities>)` (`_no subs_` when none) + `## Uncategorized` (entities of `_uncategorized/`, when any). Sub block: `- [[pulse/<sub>/<e>|<e>]]`; no entities → `_no entities_`.
- Entity = `<sub>/<e>.md` or promoted `<sub>/<e>/<e>.md` (linked `[[pulse/<sub>/<e>/<e>|<e>]]`; flat wins). Excluded: hidden files, `.<slug>.json` sidecars, non-`.md`, sub note `<sub>/<sub>.md`, `_*` names, pillar-root loose files, `_*`/invalid-slug dirs (except `_uncategorized`).
- Sort: codepoint order. Change detection: sha256 of rendered block vs current; equal → `skipped (idempotent)`, no write; a changed sub rewrites only its note and the pillar note.
- Errors (exit 1): `INVALID_INDEX` (unpaired/duplicate markers, nothing written), `INVALID_ENCODING` (non-UTF-8 folder-note, nothing written), `PILLAR_NOT_FOUND`, `INVALID_PATH`, `WRITE_FAILED` (all writes rolled back), `INVALID_ARGS` (unknown flag).
- Dispatch: `gilberto-process-structure` accepts `gilberto-capability-pulse-refresh-index` as a playbook step (`pulse-ingested`), deferred and run once at `finish`.
- Out of scope: splitting large indexes, deleting stale notes. Block rendering and merge are shared with `gilberto-capability-intelligence-refresh-index`.
