---
name: gilberto-capability-projects-archive
description: Archive an entity at `projects/<sub>/<entity>.md` from an entity template (frontmatter `type, topics, sub, created, updated`, `tags?`), routing sub (venture/editorial/...) by classification from `anatomy/playbooks/projects/sources/`. Idempotent, never overwrites, unknown sub or low confidence → sidecar proposal or `_uncategorized/`. Use to file projects content.
---

# gilberto-capability-projects-archive

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --entity=<entity> --template=<template> [--sub=<sub>] [--classification=<c> [--confidence=<0..1>] [--threshold=<0..1>]] \
  [--frontmatter='<json>'] [--confirm-sub] [--interactive]
```

Vault root: `$GILBERTO_ROOT`. Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Slugs (sub, entity, template): `^[a-z0-9][a-z0-9-]{0,63}$` → else `INVALID_SLUG`.
- Template: `anatomy/templates/projects/<template>/<template>.md`. Frontmatter = template keys + `sub` (`[<sub>]`, `[]` when uncategorized) + `--frontmatter` (`tags` optional) + `created`/`updated`; keys must match `^[A-Za-z_][A-Za-z0-9_-]*$`; validated like `mechanic-vault-new` (`INVALID_FRONTMATTER`, `TEMPLATE_NOT_FOUND`). Index refresh out of scope.
- Known sub = `anatomy/playbooks/projects/sources/<sub>.md` or existing `projects/<sub>/`. Missing config dir = no known subs.
- Routing (no `--sub`): `--classification` → the sub whose config file is named like it, or lists it in its frontmatter `classifications: [..]`. Data-driven: adding a sub = adding a config file. `--sub` wins over `--classification`. Classification is an input (e.g. from an upstream classifier); none computed here.
- Low confidence (`--confidence` < `--threshold`, default 0.7), unknown sub, unknown classification, or neither given → never write to a guessed sub:
  - interactive (`--interactive`): writes only sidecar `projects/.<entity>.proposal.json` (`entity, sub, classification, confidence, reason`), status `proposal`; ask the user; yes → re-run with `--sub=<sub> --confirm-sub`.
  - default (non-interactive, e.g. ingest): `projects/_uncategorized/<entity>.md`, `sub: []`.
- Same path + same content (frontmatter minus `created`/`updated`/`original`, body): `skipped (idempotent)`. Different content: `CONFLICT`, no overwrite.
- Flat `<e>.md` absent and promoted `<e>/<e>.md` present: that note is the existing one, compared, never a flat file written beside the folder.
- Writes atomic, rolled back on failure → `WRITE_FAILED`. Errors: exit 1, nothing written.
- Dispatch: `gilberto-process-ingest` finds this skill as `gilberto-capability-projects-archive` and runs `--source=<abs path> --pillar=projects --name=<name>` → source bytes copied unchanged to `projects/<name>` (any basename, binary-safe; never overwrites → `CONFLICT`). Result JSON is the contract above.
