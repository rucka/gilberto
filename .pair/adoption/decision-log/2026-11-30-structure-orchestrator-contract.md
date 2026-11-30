# ADL — gilberto-process-structure contract

**Date:** 2026-11-30
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `plugins/gilberto-core/skills/gilberto-process-structure` (#113)

## Decision

- Commands: `scan` (pending items + resolved playbook steps), `apply --file=<pillar>/<name> --topic --entity [--source --template]`, `finish`. SKILL.md chooses slugs; `script.py` does all filesystem work and dispatch.
- Playbook (resolved by `_lib.playbook`, #103): `structure/<pillar>-ingested.md` then `<pillar>-ingested/core.md`, then contributors by filename; `dispatch_to` merged, duplicates dropped. Entries must be `gilberto-capability-<pillar>-*` else `INVALID_PLAYBOOK`; unknown op suffix → `UNSUPPORTED_STEP`.
- `-refresh-index` steps are deferred: `apply` records them in `_ingest/.structure.refresh`, `finish` runs each once; on error the marker stays and the next `finish` retries.
- Chosen args + finished steps live in `<name>.structure.json`; on re-run they win over flags (no duplicate entity). Entity topic is read back from the archive result (`_uncategorized` for unknown topics) for `archive-source`.
- Loose file + `.ingest.json` removed only after an `archive-source` step completed (original copied to `_sources/`); otherwise kept and reported.
- Unattended source = known source (`anatomy/playbooks/<pillar>/sources/<s>.md` or an existing `<pillar>/*/<s>/`), else `ingest`.
- Nothing pending ⇒ no write (no lock/run file created).

## References

- [vault-mechanics-contracts](2026-10-29-vault-mechanics-contracts.md) · [anatomy file map](2026-10-27-anatomy-file-map.md)
