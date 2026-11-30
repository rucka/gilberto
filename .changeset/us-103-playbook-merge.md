---
'gilberto': minor
---

Playbooks are merged per event from `core.md` + one file per contributor (`_lib.playbook.resolve`). `mechanic-forge-playbook --mode=core` writes `<event>/core.md`; plugin manifest `gilberto.playbooks` keys are `<domain>/<event>` (breaking: no longer `<pillar>/<event>`); plugin name `core` is reserved.
