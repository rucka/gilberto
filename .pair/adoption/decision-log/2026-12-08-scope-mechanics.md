# ADL — scope mechanics: resolver, scope-move semantics

**Date:** 2026-12-08
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `plugins/gilberto-core/skills/{_lib/scopes.py,mechanic-forge-scope,mechanic-scope-move}` (#76)

## Context

ADR-0004 fixes the layout; edge semantics of resolver and move were open.

## Decision

- **Resolver pillars**: `projects|intelligence|journal|_ingest` (ADR-0004 names), independent of `validate.PILLARS` (`journey` etc. stay person-level, never scoped). Absent `anatomy/scopes.md` = empty registry = root-only.
- **Move selection**: a file moves `tag→folder` only when frontmatter `scope` is `<slug>` or `[<slug>]`; multi-scope lists stay (ambiguous owner). `folder→tag` moves every file under the scope's content pillars; `_ingest` and the scope folder-note stay.
- **Frontmatter**: `scope` is set on `folder→tag` and left as is on `tag→folder`.
- **Links**: only full-path wikilinks are rewritten (also `|alias`, `#heading`, `.md`, embeds), one pass vault-wide, hidden dirs skipped.
- **Rollback**: conflicts checked before any write; later failure restores originals and removes created files/dirs.
- **Folder-note**: `type: "pillar-scope"` (accepted by `validate.frontmatter` scope prefix `pillar`).

## References

- [ADR-0004](../tech/adr/0004-scopes.md)
