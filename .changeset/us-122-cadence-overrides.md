---
'@foomakers/gilberto-vault-bootstrap': minor
---

Seed `anatomy/preferences.md > ## Cadences` with `morning-briefing: 07:00` and `reflect-day: 22:00`; add skill-side `_lib/cadences.py` (`daily()` reader, `apply()` plist `StartCalendarInterval` rewrite + guarded launchctl reload). Wiring into surface/reflect `activate.py` pending #116/#120.
