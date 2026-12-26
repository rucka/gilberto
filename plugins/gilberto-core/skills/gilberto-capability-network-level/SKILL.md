---
name: gilberto-capability-network-level
description: Assign a registered relationship level to an existing person or company.
---

# gilberto-capability-network-level

Run from this skill directory with `GILBERTO_ROOT` set to the vault. Report the JSON result and stop on errors.

```bash
python3 script.py --kind=people --slug=example --level=friend
```

Use the explicit level requested by the user. `--kind` accepts `people` (default) or `companies`. Only names in `anatomy/anatomy.md` under `## Relationship levels` are valid. On `UNKNOWN_LEVEL`, report the missing registration. Use `mechanic-forge-relationship-level` separately if requested. Reassigning the same level skips the write.
