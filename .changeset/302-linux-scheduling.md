---
'gilberto': minor
---

Schedule gilberto routines on Linux and WSL. Install writes inactive systemd user units (or cron fragments when no user manager is available) for the morning briefing, daily reflection and ingest; step 8 reports `skipped` when neither backend exists. Each process skill activates its job on first run (`systemctl --user enable --now`, or a marked crontab block), follows `## Cadences`, and never re-enables a job you masked or removed.
