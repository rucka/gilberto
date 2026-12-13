---
name: gilberto-capability-intelligence-refresh-state
description: Update the managed state block in `intelligence/intelligence.md` (topic/source/entity/uncategorized counts, last ingest, stale topics). Idempotent, user content and the index block untouched. Use from reflect or when pillar health looks stale.
---

# gilberto-capability-intelligence-refresh-state

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" [--date=YYYY-MM-DD]
```

Vault root: `$GILBERTO_ROOT`. `--date` default today (local). Surface the stdout JSON `{status, written, skipped, errors, state: {topics, sources, entities, uncategorized, lastIngest, stale: [{topic, lastActivity}]}}` as-is; prose is on stderr.

- Block between `<!-- gilberto:state -->` / `<!-- /gilberto:state -->` in `intelligence/intelligence.md`; absent → appended at end. Missing note → created `type: intelligence-index`. On change only the block and `updated` (= `--date`) change; no run timestamp in the block.
- Counts use refresh-index entity rules: topics = slug folders (not `_*`), sources/entities under topics, `uncategorized` = entities of `_uncategorized/`.
- `Last ingest: YYYY-MM-DD` = max frontmatter `created` over all entities; none → `never`.
- Stale topic: latest activity (max over entities of `updated`, else `created`) older than `--date` − `topic-stale-days` (`anatomy/preferences.md > ## Thresholds`, default 30, absent/invalid logged), or no dated entity → `- [[intelligence/<t>/<t>|<t>]] (<date>|never)`; none → `_no stale topics_`. `_uncategorized` never stale.
- Unparseable/undated entity: counted, excluded from dates, logged.
- Unchanged vault + same `--date` → `skipped (idempotent)`, no write.
- Errors (exit 1): `INVALID_STATE` (unpaired/duplicate markers), `INVALID_ENCODING`, `PILLAR_NOT_FOUND`, `WRITE_FAILED` (rolled back), `INVALID_ARGS` (bad `--date`, unknown flag).
