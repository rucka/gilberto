---
name: gilberto-capability-journey-daily-link-day
description: Create the daily note `journey/YYYY/MM/YYYY-MM-DD.md` when missing (from `anatomy/templates/journey/day/day.md`) and link it to the vault entities created or updated that day, as an additive managed block under `## Links`. Idempotent, user content untouched. Use before briefing, summary or capture to ensure the day hub.
---

# gilberto-capability-journey-daily-link-day

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" [--date=YYYY-MM-DD]
```

Vault root: `$GILBERTO_ROOT`. No `--date`: today (local). Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Day note `journey/YYYY/MM/<date>.md`, root scope only. Missing → created in one transaction like `mechanic-vault-new --pillar=journey --path=YYYY/MM --slug=<date> --template=day` (frontmatter `type: journey-day, topics: [], created, updated`; sections `## Briefing`, `## Summary`, `## Links`). No built-in fallback: template absent → `TEMPLATE_NOT_FOUND`.
- Entities: `.md` under `me pulse projects intelligence network` whose frontmatter `created` or `updated` equals the date. Excluded: hidden files, `.<slug>.json` sidecars, `_*` dirs except `_uncategorized`, pillar notes `<p>/<p>.md`, `*-index` types, intelligence topic/source notes, `anatomy/`, `journey/`. Unparseable frontmatter → entity skipped, logged on stderr.
- Managed block `<!-- gilberto:day-links -->` / `<!-- /gilberto:day-links -->` (absent → inserted at the end of the `## Links` section, before the next `## ` heading; `## Links` appended when missing): `### <pillar>` → `- [[<path-no-ext>|<name>]]`, codepoint-sorted; none → `_no entities_`. Additive: existing links kept, new merged, never pruned (dangling → `gilberto status`).
- Block unchanged → `skipped (idempotent)`, no write. On change only the block and `updated` change; the rest is byte-stable.
- Errors (exit 1, nothing written): `INVALID_ARGS` (bad/unknown flag, invalid `--date`), `TEMPLATE_NOT_FOUND`, `INVALID_INDEX` (unpaired/duplicate markers), `INVALID_ENCODING` (non-UTF-8 day note), `PILLAR_NOT_FOUND`, `INVALID_PATH`, `INVALID_FRONTMATTER` (template), `WRITE_FAILED` (rolled back).
- Out of scope: scopes, `## Agenda`, briefing/summary content.
