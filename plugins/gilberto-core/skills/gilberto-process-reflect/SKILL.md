---
name: gilberto-process-reflect
description: REFLECT step — `/gilberto-process-reflect day` consolidates the day into a managed narrative block in the day note `## Summary` (entities cited as wikilinks), then runs the EVOLVE check. Run by the `reflect-day` launchd job (22:00) and the SessionEnd hook (first end of the day), or manually. Use to consolidate a day.
---

# gilberto-process-reflect

REFLECT step, cadence `day`. You write the narrative; `script.py` does every filesystem action (playbook, day note, lock, block write, EVOLVE dispatch) — never reimplement it, never write in the vault yourself. `--date=YYYY-MM-DD` optional (default today, local).

Playbook: `anatomy/playbooks/reflect/day/core.md` first, then contributor files in filename order (#103 merge, `dispatch_to` duplicates dropped).

## Run

1. `python3 script.py day prepare [--date=D]` → `{status, written, skipped, errors, date, note, entities, journal, agentSteps, unchanged}`. Runs `gilberto-capability-journey-daily-link-day` first (creates the day note when missing). `unchanged: true` (`skipped (idempotent)`) or `skipped (locked)` ⇒ skip to step 4. Error ⇒ surface and stop.
2. Narrative, from `entities` (vault paths, no `.md`), the entity notes, `journal` (`## Journal` from capture) and each installed `agentSteps[].step` (`gilberto-capability-intelligence-summarize` → summary text, `gilberto-capability-intelligence-distill` → its `scan`/`apply` flow). Not installed ⇒ skip it, continue. Write Markdown to a temp file outside the vault: facts only from those notes, every entity cited as `[[<path>|<name>]]`. No entities ⇒ no file.
3. `python3 script.py day write [--date=D] [--narrative-file=<file>]` → `{status, written, skipped, errors}`. Surface as-is.
4. Done. After the summary `write` runs `gilberto-capability-anatomy-evolution-check` (EVOLVE); missing ⇒ `STEP_MISSING` in `skipped`.
5. ACT follow-up: see `## ACT follow-up`.

Outcomes: `ok` (block `<!-- gilberto:day-summary -->` in `## Summary` written or replaced; only the block and `updated` change, bytes outside are stable; no entities ⇒ `_no activity_`) · `skipped` (`skipped (idempotent)` day inputs unchanged since the last run, nothing written · `skipped (locked)` another run active, e.g. hook and launchd together) · `error` (exit 1, nothing written: `NO_PLAYBOOK` · `INVALID_PLAYBOOK` · `INVALID_INDEX` unpaired/duplicate markers · `INVALID_NARRATIVE` an entity not cited as `[[wikilink]]` · `INVALID_ENCODING` · `NOT_FOUND` · `INVALID_ARGS` · link-day's own error · `WRITE_FAILED`). Missing capability ⇒ `<skill>: STEP_MISSING` in `skipped`, run continues.

Hook and launchd exit 0 even when this skill fails. Root scope only.

## ACT follow-up

Manual interactive runs only. Unattended ⇒ no offer, no question, when any env signal is set: `GILBERTO_HOOK=1` (SessionEnd hook), `XPC_SERVICE_NAME=com.foomakers.gilberto.reflect-day` (`reflect-day` launchd job), `GILBERTO_UNATTENDED=1`. Offer only once the summary `write` returned `ok` with a narrative. No offer when the result is `_no activity_`, `skipped (idempotent)`, `skipped (locked)` or an error (exit 1). `gilberto-process-act` not installed ⇒ omit the offer silently.

- Otherwise end with exactly one line: "Want to act on this? Tell me the action and I'll hand it to `/gilberto-process-act`." — after the run report, never inside the summary; the day note stays unchanged.
- The user states an action ⇒ build the intention from their words and hand over to `/gilberto-process-act` (its `plan`, the explicit `yes`, `run`); never propose an intention yourself, no confirmation bypass. Here: never dispatch a utility, never write `## Actions`.
- Ignored or declined ⇒ nothing runs, nothing is written.

## Activation

`python3 activate.py` loads `com.foomakers.gilberto.reflect-day` (plist written by `gilberto install`) → `{status: loaded | already-loaded | skipped, reason?}`; non-macOS, plist or skill missing ⇒ `skipped`, never an error.

## Cadences

`activate.py` reads `reflect-day: HH:MM` from `anatomy/preferences.md > ## Cadences` (default `22:00`; missing/invalid ⇒ default, logged to stderr) and rewrites the plist `StartCalendarInterval` when it differs → `{status: rescheduled, time}`; plist then reloaded (`bootout` + `bootstrap`) only when loaded. Run by the job itself (`XPC_SERVICE_NAME` = label) ⇒ reload skipped, `reload: deferred`, applies next load. Equal ⇒ plist untouched. Foreign/unreadable plist ⇒ `INVALID_PLIST` (exit 1, plist untouched).
