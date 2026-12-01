---
name: gilberto-capability-anatomy-evolution-check
description: EVOLVE check for reflect — proposes new topics, sources and playbooks from observed vault patterns as accept/reject items in the daily note `## Summary`, and applies accepted ones via `mechanic-forge-*`. Idempotent, atomic. Use from reflect-day or to review pending anatomy proposals.
---

# gilberto-capability-anatomy-evolution-check

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" [--date=YYYY-MM-DD]
```

Vault root: `$GILBERTO_ROOT`. `--date` default today (local). Surface the stdout JSON `{status, written, skipped, errors, proposals: [{kind, key, count}], applied: [{kind, key, outcome}]}` as-is; prose is on stderr.

Order per run: read back decisions and apply → detect → write block. N = `evolve-min-pattern-frequency` (default 3), lookback = `evolve-lookback-days` (default 7), both in `anatomy/preferences.md > ## Thresholds` (absent/invalid → default, logged).

- Detectors: **topic** — ≥ N entities in `intelligence/_uncategorized/` sharing frontmatter tag `t` (valid slug, not in `anatomy/topics.md`) → `--slug=t --seed=intelligence`; **source** — ≥ N entities under source `ingest` whose `original` is an http(s) URL of host `h` with no registered source on `h` → `--type=http --url=<scheme>://h --cadence=weekly --target-pillar=intelligence --target-topic=<most frequent registered topic>` (none → logged, not proposed); **playbook** — ≥ N flat `<pillar>/<name>` + `.ingest.json` and no `structure/<pillar>-ingested` playbook → `--domain=structure --event=<pillar>-ingested --mode=core`.
- Block in `journey/YYYY/MM/YYYY-MM-DD.md > ## Summary` between `<!-- gilberto:evolve -->` / `<!-- /gilberto:evolve -->` (section appended when missing): `### Evolution proposals`, one item per proposal `- <kind> \`<key>\` — <count> <!-- gilberto:evolve-item {json} -->` with sub-items `  - [ ] accept` / `  - [ ] reject`; none → `_no evolution proposals_`. Sorted by `<kind>:<key>`; no timestamp; bytes outside the block (and `updated`) stable.
- Accept ticked (notes within lookback of `--date`): runs `mechanic-forge-<kind>` with whitelisted keys of the stored JSON (list args, no shell; found like ingest's archive dispatch); sub-items → `  - accepted <date>`. Mechanic `skipped (idempotent)` counts as applied. Error: line kept `  - [x] accept — error: <CODE>`, retried next run.
- Reject ticked: `- evolve-reject: <kind>:<key>` appended once to `anatomy/preferences.md > ## Silence`; sub-items → `  - rejected <date>`; silenced ids are never proposed again.
- Both ticked: untouched, logged. Same id decided in several notes: newest note wins.
- Unchanged vault + same `--date` → `skipped (idempotent)`.
- Errors (exit 1): `NOTE_NOT_FOUND`, `INVALID_EVOLVE_BLOCK` (today's note; older notes are skipped + logged), `INVALID_ENCODING`, `INVALID_ARGS`, `WRITE_FAILED` (rolled back). Per item, logged: `INVALID_PROPOSAL` (malformed/unknown-kind JSON, line untouched), `MECHANIC_MISSING` (as mechanic error, in `applied`).
- Out of scope: weekly/monthly/yearly proposals, re-filing uncategorized entities after topic accept, other pillars' detectors.
