---
name: gilberto-capability-projects-status
description: Read project status counts and per-project wikilinks for briefings, reflection and direct queries.
---

# gilberto-capability-projects-status

Run from this skill directory with `GILBERTO_ROOT` set to the vault. Report the JSON result and stop on errors.

Run `python3 script.py` without arguments. Return `counts` by status and `projects` with `path`, `link` and `status`. Cite the returned links. This operation is read-only.

Includes flat and promoted notes in project folders and `_uncategorized/` (flat wins). Folder notes with a status count as projects. Other folder notes are skipped. A project without a status is reported as `unspecified`.
