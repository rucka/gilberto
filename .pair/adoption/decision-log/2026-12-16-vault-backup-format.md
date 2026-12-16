# ADL — Vault backup format, credentials, exclusions

**Date:** 2026-12-16
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `gilberto-process-vault-backup`, `_lib/backup.py`, `connector-{dropbox,google,internxt}` transports (#308)

## Context

Owners need to back up and restore the vault on the same or another machine, to a local/sync folder or to Dropbox, Google Drive or Internxt, without an assistant at run time.

## Decision

- **Layout**: `gilberto-backup/<vault-id>/objects/<sha256>` + `snapshots/<UTC>.json`. Objects are content-addressed, so only new content uploads. A snapshot manifest lists `path`, `size`, `sha256` and is written **last**; an interrupted run leaves the previous snapshot latest.
- **Transport contract**: `put|get|exists|list`. Sync folders and mounted paths use the local transport; provider APIs are remote transports in their connector plugins.
- **Retention**: keep all snapshots, never delete. Prune is a follow-up.
- **Encryption**: none added in v1; provider encryption applies (Internxt end-to-end). Docs say so.
- **Credentials**: never in the vault or manifest. Dedicated write profiles: Dropbox app folder + refresh token in keychain; Google `drive.file`; Internxt CLI WebDAV on 127.0.0.1 with pinned certificate.
- **Scheduler**: reuse `_lib/{launchd,linux,taskscheduler,cadences}`, label `com.foomakers.gilberto.backup`; the job runs `python3 script.py run`, no model call; runs never overlap (lock).
- **Inclusion**: all user vault data, including `_ingest`. Excluded only: documented caches, repository internals (`.git`), pre-restore copies, secrets stored outside the vault. Excluded sensitive in-vault data is disclosed with an explicit opt-in to include it.
- **Restore**: preview, confirmation, staging hash-verify, overwritten files copied aside, local-only kept, never deletes; unsafe paths and non-vault non-empty targets refused.
- **Cloud scheduling**: only with `auto_write: [backup]` ([ADR-0003 amendment](../tech/adr/0003-connector-plugins.md)).

## Overturn conditions

- Plain mirror instead of content-addressed store: if dedup or versioning proves unneeded.
- Age encryption with keychain passphrase (`_lib/bundle.py`): if owners require provider-independent confidentiality.
- Prune: when storage growth becomes a reported problem.

## References

- [ADR-0003](../tech/adr/0003-connector-plugins.md)
