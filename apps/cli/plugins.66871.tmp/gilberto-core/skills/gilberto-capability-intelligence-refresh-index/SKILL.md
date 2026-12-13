---
name: gilberto-capability-intelligence-refresh-index
description: Rebuild the folder-notes `intelligence/intelligence.md` (topics + counts, `Uncategorized`) and `intelligence/<topic>/<topic>.md` (entities by source, split into sub-indexes above the threshold) as a deterministic managed block. Idempotent, user content outside the block untouched. Use after archiving or when the index looks stale.
---

# gilberto-capability-intelligence-refresh-index

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py"
```

Vault root: `$GILBERTO_ROOT`. No args: full rebuild. Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Notes: pillar `intelligence/intelligence.md`, per topic `intelligence/<t>/<t>.md`. Missing → created (pillar `type: intelligence-index`; topic from `anatomy/templates/intelligence/topic/topic.md` or the `mechanic-forge-topic` default).
- Managed block between `<!-- gilberto:index -->` / `<!-- /gilberto:index -->`; absent → appended at end. Everything outside the block is byte-stable; on change only the block and `updated` change.
- Pillar block: `- [[intelligence/<t>/<t>|<t>]] (<entities>)` + `## Uncategorized` (entities of `_uncategorized/`, when any). Topic block: `### <source>` → `- [[intelligence/<t>/<s>/<e>|<e>]]`; no entities → `_no entities_`.
- Entity = `<t>/<s>/<e>.md` or promoted `<t>/<s>/<e>/<e>.md`. Excluded: hidden files, `.<slug>.json` sidecars, non-`.md`, source note `<s>/<s>.md`, pillar-root loose files, `_*`/invalid-slug dirs (except `_uncategorized`).
- Sort: codepoint order. Change detection: sha256 of rendered block vs current; equal → `skipped (idempotent)`, no write.
- Errors (exit 1): `INVALID_INDEX` (unpaired/duplicate markers, nothing written), `INVALID_ENCODING` (non-UTF-8 folder-note, nothing written), `PILLAR_NOT_FOUND`, `INVALID_PATH`, `WRITE_FAILED` (all writes rolled back), `INVALID_ARGS` (unknown flag).
- Oversize split (`index-max-entries` in `anatomy/preferences.md > ## Thresholds`, default 200, absent/invalid logged): topic > N → topic block lists `- [[intelligence/<t>/<s>/<s>|<s>]] (<count>)`; source notes `<t>/<s>/<s>.md` list entities, or `_index/<k>` buckets (`- [[intelligence/<t>/<s>/_index/<k>|<k>]] (<count>)`) when the source > N, split recursively by slug key (dated `YYYY`/`YYYY-MM`/`YYYY-MM-DD`, else char prefix). `_uncategorized` > N: `## Uncategorized` lists sources. ≤ N → output unchanged. Stale sub-indexes are logged, never deleted. `gilberto-capability-intelligence-split-index` runs the same refresh.
- Entities exclude `_*` names.
- Out of scope: pulse/projects split, scopes, deleting stale sub-indexes.
