---
name: projects-editorial-capability-linkedin-ingest
description: Turn LinkedIn engagement data (connector-social API output, or a manual analytics export dropped in `_ingest/`) into one structured engagement file for projects-editorial analytics. Idempotent, atomic, no scraping; use when editorial analytics needs LinkedIn post metrics.
---

# projects-editorial-capability-linkedin-ingest

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" [--api=_ingest/<connector-social.json>] [--export=_ingest/<export.csv>]
```

Vault root: `$GILBERTO_ROOT`. At least one of `--api` / `--export`. Both paths must be files inside `$GILBERTO_ROOT/_ingest/`.

- Path selection: `--api` readable → API path (`source: api`); `--api` unreadable/absent and `--export` given → export path, result carries `apiUnavailable: true`. Result `path` is always `api` or `export`. A readable but malformed API file is an error, never a silent fallback.
- Output: `projects/editorial/linkedin-engagement.json` = `{schema: 1, rows: [...]}`, rows sorted by `(post_id, date)`. Row: `post_id, date (ISO), impressions, reactions, comments, shares, clicks, source (api|export)`. Single schema for both paths.
- Idempotent: upsert keyed by `post_id + date`; re-ingesting the same file changes nothing. Rows of other posts are kept.
- Export (CSV): tolerant header mapping, case-insensitive (`Post ID`/`Post URL`, `Post publish date`/`Created date`, `Impressions`, `Reactions`/`Likes`, `Comments`, `Reposts`/`Shares`, `Clicks`). Dates `YYYY-MM-DD`, `MM/DD/YYYY`, `DD Mon YYYY`, `Mon DD, YYYY`. Thousands separators accepted.
- Missing metric column or blank cell → `null`, never `0`. Unknown columns ignored and listed in `unknownColumns`.
- API payload (connector-social, stubbed until #68): `{"posts":[{post_id, date, impressions?, reactions?, comments?, shares?, clicks?}]}`. Absent metric → `null`.
- Empty export (zero bytes or header only) → 0 rows, `notice`, success; output file still written/merged.
- Errors (exit 1, nothing written, output untouched): `MALFORMED_EXPORT`, `MALFORMED_API`, `CORRUPT_OUTPUT`, `INVALID_PATH`, `INVALID_ARGS`.
- No network, no scraping, no unofficial endpoints (ADR-0003): the script only reads local files. API credentials stay in connector-social.
- Scope-aware output deferred (ADR-0004).
