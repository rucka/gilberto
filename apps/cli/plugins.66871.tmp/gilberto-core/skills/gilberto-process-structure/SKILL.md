---
name: gilberto-process-structure
description: STRUCTURE step after ingest — turn each item archived flat in a pillar (`intelligence/<name>` + `<name>.ingest.json`) into a structured entity by running the pillar's `structure/<pillar>-ingested` playbook (archive, keep original, refresh index). Invoked by `gilberto-process-ingest` when it archived ≥ 1 file, or manually. Use to file ingested items.
---

# gilberto-process-structure

STRUCTURE step. You pick `topic`/`source`/`entity`/`template` per item; `script.py` does every filesystem action and dispatch — never reimplement a capability, never move or write in the vault yourself.

Playbook: `anatomy/playbooks/structure/<pillar>-ingested.md` or `<pillar>-ingested/core.md` (core first), then contributor files `<pillar>-ingested/<contributor>.md` in filename order; `dispatch_to` lists merged, duplicates dropped.

## Run

1. `python3 script.py scan` → `{status, items, noPlaybook, invalid, ignored, refreshPending}`. `status: skipped` (`locked`) ⇒ another run is active: stop. `items[]`: `{file: "<pillar>/<name>", steps, chosen?}`. `noPlaybook` (pillar without playbook, e.g. pulse): left untouched. `invalid` (`INVALID_PLAYBOOK`): nothing dispatched for that pillar. `ignored`: `NO_SIDECAR` / `ORPHAN_SIDECAR`, left alone.
2. For each item read the file (and its `.ingest.json`), choose slugs (`^[a-z0-9][a-z0-9-]{0,63}$`): `topic` (a topic in `anatomy/topics.md`, else any slug: unregistered ⇒ `_uncategorized`), `source` (known source, else omit ⇒ `ingest`; never a new one), `entity` (short title slug), `template` (omit ⇒ `note`). Item with `chosen` ⇒ re-run: pass nothing new, chosen args are reused.
3. `python3 script.py apply --file=<pillar>/<name> --topic=<t> --entity=<e> [--source=<s>] [--template=<tpl>]` → `{status, file, written, skipped, errors, removed}`. Steps run in playbook order, by op suffix: `-archive` (`--topic --source --entity --template`), `-archive-source` (`--topic --source --entity --file=<loose file>`, topic as resolved by archive), `-refresh-index` (deferred, once per run). Other suffix ⇒ `UNSUPPORTED_STEP`.
4. After all items: `python3 script.py finish` → runs the deferred `refresh-index` once; run `finish` even if some items failed.

`apply` outcomes (exit 0): `ok` (loose file + `.ingest.json` removed only when an `-archive-source` step completed, i.e. the original is in `_sources/`; without one the loose file is kept and reported in `skipped`) · `skipped` (`locked`, `NO_PLAYBOOK`) · `error` (`STEP_MISSING` capability not installed · `UNSUPPORTED_STEP` · `INVALID_PLAYBOOK` · the capability's error e.g. `CONFLICT`, `SOURCE_UNCONFIRMED`): item stays, `<name>.error.md` written (not for `INVALID_PLAYBOOK`), chosen args kept in `<name>.structure.json`; a re-run reuses them, finished steps return `skipped (idempotent)`. Exit 1: `INVALID_PATH`, `NOT_FOUND`, `INVALID_SLUG`, `INVALID_ARGS`.

`finish` error (e.g. `INVALID_INDEX`): entities kept, `<ingest>/.structure.refresh` kept, next `finish` retries. Nothing pending ⇒ nothing written.

One run at a time: `scan` records its parent pid in `_ingest/.structure.run`; `apply`/`finish` take `_ingest/.structure.lock` non-blocking. Run scan, applies and finish from the same parent process.
