---
'gilberto': minor
---

`/gilberto-process-surface morning-briefing`: the 07:00 job fills `## Briefing` in today's day note (managed block) with a narrative of the intelligence changes since yesterday, driven by the seeded `surface/morning-briefing` playbook (plugin contributors merge after core). Idempotent per day (`--force` rewrites); loads its launchd job on first run.
