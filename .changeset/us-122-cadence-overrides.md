---
'@foomakers/gilberto-vault-bootstrap': minor
---

Seed `anatomy/preferences.md > ## Cadences` with `morning-briefing: 07:00` and `reflect-day: 22:00`; add skill-side `_lib/cadences.py` (`daily()` reader, `apply()` plist `StartCalendarInterval` rewrite + guarded launchctl reload). Surface/reflect `activate.py` call `apply()`: `preferences.md` cadence overrides the plist time on activation (`rescheduled`, reload deferred when run by the job itself).
