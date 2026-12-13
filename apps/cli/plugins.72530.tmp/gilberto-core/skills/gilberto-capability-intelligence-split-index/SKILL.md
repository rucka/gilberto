---
name: gilberto-capability-intelligence-split-index
description: Split oversized intelligence indexes into source/bucket sub-indexes once they exceed `index-max-entries` (`anatomy/preferences.md > ## Thresholds`, default 200). Runs the same full split-aware refresh as refresh-index; idempotent, user content outside the managed block untouched. Use when an index is too long to read or after changing the threshold.
---

# gilberto-capability-intelligence-split-index

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py"
```

Vault root: `$GILBERTO_ROOT`. No args. Same writer and transaction as `gilberto-capability-intelligence-refresh-index`; surface the stdout JSON `{status, written, skipped, errors}` as-is, prose is on stderr.

- Threshold: `` `index-max-entries: N` `` under `## Thresholds` in `anatomy/preferences.md` (bare form accepted). Absent/invalid (not int ≥ 1) → 200, logged. Counts entity links per block.
- Topic ≤ N: output identical to refresh-index, nothing split. Topic > N: topic block lists `- [[intelligence/<t>/<s>/<s>|<s>]] (<count>)`; each source note `<t>/<s>/<s>.md` lists its entities, or buckets when the source > N.
- Buckets: `<t>/<s>/_index/<k>.md` (`type: intelligence-index`), linked `- [[intelligence/<t>/<s>/_index/<k>|<k>]] (<count>)`. A bucket > N splits again, recursively; other buckets never move. An undated key shaped like a dated one (`YYYY`, `YYYY-MM`) gets a `~` suffix, so a bucket's name never depends on other entities.
- Keys from the entity slug only: dated `^\d{4}-\d{2}-\d{2}` → `YYYY`, `YYYY-MM`, `YYYY-MM-DD`, then +1 char; else prefix of 1, 2, 3… chars.
- `_uncategorized` > N: pillar `## Uncategorized` lists its sources, split the same way.
- Same marker block, sha256 skip, `updated` rule and atomic rollback as refresh-index; unchanged vault → `skipped (idempotent)`.
- Never deleted: stale sub-indexes (logged `stale sub-index: <path>`). A slug equal to its bucket key is listed directly in that bucket, beside its sub-bucket links (no unsplittable case).
- Entities exclude `_*` names; `_index` is never an entity or source.
- Errors: as refresh-index (`INVALID_INDEX`, `INVALID_ENCODING`, `PILLAR_NOT_FOUND`, `INVALID_PATH`, `WRITE_FAILED`, `INVALID_ARGS`).
- Out of scope: pulse/projects split, scopes, promoting file → folder entities, deleting stale sub-indexes.
