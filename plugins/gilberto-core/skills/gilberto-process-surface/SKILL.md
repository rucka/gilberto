---
name: gilberto-process-surface
description: SURFACE step — `morning-briefing` fills `## Briefing` in today's day note with a narrative of what is new, from the `surface/morning-briefing` playbook steps. Triggered by the 07:00 launchd job (`claude -p "/gilberto-process-surface morning-briefing"`) or manually. Use to (re)generate the morning briefing.
---

# gilberto-process-surface

SURFACE step. You compose the narrative; `script.py` does every filesystem action. Unattended: never ask questions, never use the network, never read or write outside `$GILBERTO_ROOT`. Only `morning-briefing` exists.

## First run: activation

```bash
python3 "$(dirname "$0")/activate.py"
```

Idempotent. Loads `com.foomakers.gilberto.morning-briefing` via `launchctl bootstrap` when this skill is installed and the plist exists (written by `gilberto install`). Output: JSON `status` = `loaded` | `already-loaded` | `skipped` (+ `reason`). Exit 1: `LAUNCHCTL_FAILED`.

## Run

1. `python3 script.py plan [--date=YYYY-MM-DD] [--force]` → `{status, date, window: {since, until}, note, steps: [{skill, contributor}]}`. `date` default = today (local); window = day before..date. `status: "skipped (idempotent)"` (briefing block already non-empty; `--force` overrides) ⇒ stop, write nothing. Steps = merged `dispatch_to` of `anatomy/playbooks/surface/morning-briefing/` (core first, then plugin contributors). Exit 1: `PLAYBOOK_NOT_FOUND`, `INVALID_PLAYBOOK` (entry not ending `-summarize`), `INVALID_BRIEFING`, `INVALID_ENCODING`, `INVALID_ARGS`.
2. Ensure the note: run `gilberto-capability-journey-daily-link-day --date=<date>`. Failure or missing ⇒ stop (the note must exist for `write`).
3. For each step, in order, run the skill `<skill>` with `--since=<since> --until=<until>`. It is read-only and returns text. Skill missing or failing ⇒ that part is `_<skill> unavailable_`; continue.
4. Compose ONE Markdown narrative: facts only from step outputs, wikilinks exactly as returned, no invention, no headings above `###`. A step with nothing to report contributes nothing; every step empty ⇒ the body is `_nothing new_`.
5. Write the body to a temp file, then `python3 script.py write --date=<date> --body=<file>`. Delete the temp file.

## `write`

Replaces the content between `<!-- gilberto:briefing -->` and `<!-- /gilberto:briefing -->` under `## Briefing` (block inserted at section end; section + block appended when missing) and bumps frontmatter `updated`. All other bytes stay; atomic, rolled back on failure. Exit 1: `NOTE_NOT_FOUND` (nothing written), `INVALID_BRIEFING` (unpaired/duplicate markers), `INVALID_ENCODING`, `INVALID_ARGS` (bad `--date`, unknown flag, unreadable/empty `--body`, body containing the markers), `WRITE_FAILED`.

## Cadences

`activate.py` reads `morning-briefing: HH:MM` from `anatomy/preferences.md > ## Cadences` (default `07:00`; missing/invalid ⇒ default, logged to stderr) and rewrites the plist `StartCalendarInterval` when it differs → `{status: rescheduled, time}`; plist then reloaded (`bootout` + `bootstrap`) only when loaded. Run by the job itself (`XPC_SERVICE_NAME` = label) ⇒ reload skipped, `reload: deferred`, applies next load. Equal ⇒ plist untouched. Foreign/unreadable plist ⇒ `INVALID_PLIST` (exit 1, plist untouched).
