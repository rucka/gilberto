# ADL — Path A entry renamed to the single `/gilberto` skill

**Date:** 2026-12-16
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `plugins/gilberto-core` skill entry, docs, smoke scripts (#303)

## Context

ADR-0002 names the Path A entry `/gilberto-process-vault-bootstrap`. Users need one conversational entry to set up a vault, run CLI commands and ask questions.

## Decision

- The bootstrap skill directory moves to `skills/gilberto` (name `gilberto`); `script.py` and its tests are unchanged.
- No alias: `gilberto-process-vault-bootstrap` is removed from the manifest, docs, translations and smoke scripts.
- `/gilberto` routes: bootstrap, supported CLI commands (`install`, `plugin *`), owning vault skills, cited Q&A. `status`/`update` stay unsupported placeholders.
- The CLI stays the only filesystem mutator; the dual-entry decision of ADR-0002 is unchanged. Only the entry name changes.

## References

- [ADR-0002](../tech/adr/0002-distribution-and-dual-entry-bootstrap.md) — entry name superseded here; historical text kept
