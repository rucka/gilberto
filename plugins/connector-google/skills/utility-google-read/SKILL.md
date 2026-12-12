---
name: utility-google-read
description: Refresh one Journey day from Google Calendar on explicit request.
---

# Refresh the daily agenda

Run `python3 script.py --refresh --timezone Europe/Rome` with the requested timezone and `GILBERTO_ROOT` set to the vault. Optional flags are `--date YYYY-MM-DD`, `--profile work` and `--target projects/Team`.

Report the JSON result. Never switch profiles on failure.
