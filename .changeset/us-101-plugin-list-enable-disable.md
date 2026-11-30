---
'gilberto': minor
---

`gilberto plugin list|enable|disable`: toggle a plugin's contributions and `Enabled` registry column (stash under `anatomy/.plugins/<name>/`, `--dry-run`, atomic with rollback). `install` merges `gilberto.preferences` into `anatomy/preferences.md` as marker blocks; `remove` cuts them. `install --force` on a disabled plugin is refused.
