---
name: gilberto-capability-network-refresh-index
description: Refresh the people and company wikilinks in `network/_index.md` after a contact changes.
---

# gilberto-capability-network-refresh-index

Run from this skill directory with `GILBERTO_ROOT` set to the vault. Report the JSON result and stop on errors.

Run `python3 script.py`. The index lists flat contact notes by slug under People and Companies. Only the managed index block and modification date change. Replays skip identical output. If markers are damaged or duplicated, report `INVALID_INDEX` and preserve the file.
