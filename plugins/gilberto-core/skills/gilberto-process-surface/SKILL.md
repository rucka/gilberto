---
name: gilberto-process-surface
description: SURFACE step — `morning-briefing` fills `## Briefing` in today's day note (07:00 launchd job or manual); `weekly`, `pre-meeting --meeting=<subject>` and `on-demand --query=<text>` return a narrative to the user without writing the vault. Each is driven by its `surface/<archetype>` playbook steps, then plugin `surface` routes. Use to (re)generate the briefing or to get context when asked.
---

# gilberto-process-surface

SURFACE step. You compose the narrative; `script.py` does every filesystem action. Never use the network, never read or write outside `$GILBERTO_ROOT`. `morning-briefing` is unattended: never ask questions. Archetypes: `morning-briefing` (default), `weekly`, `pre-meeting`, `on-demand` — invoked as `/gilberto-process-surface <archetype> [flags]`.

For project status and contact lookups, use `gilberto-capability-projects-status` and the `read` or `list` verbs of `gilberto-capability-network-people` or `gilberto-capability-network-companies`. Cite their wikilinks. Keep briefings read-only for these notes.

## First run: activation

```bash
python3 "$(dirname "$0")/activate.py"
```

Idempotent. Loads `com.foomakers.gilberto.morning-briefing` via `launchctl bootstrap` when this skill is installed and the plist exists (written by `gilberto install`). Output: JSON `status` = `loaded` | `already-loaded` | `skipped` (+ `reason`). Exit 1: `LAUNCHCTL_FAILED`. Only for `morning-briefing`; the other archetypes have no job.

## Plan

`python3 script.py plan [--archetype=A] [--date=YYYY-MM-DD] [--force] [--meeting=<subject>] [--query=<text>]` → `{status, archetype, date, window: {since, until}, query, note, steps: [{skill, contributor}], routes: [{plugin, skill}]}`.

- `A` = `morning-briefing` (default) | `weekly` | `pre-meeting` | `on-demand`; `date` default = today (local).
- Window: `morning-briefing` date-1..date; `weekly` date-6..date; `pre-meeting` / `on-demand` date-29..date.
- `pre-meeting` requires non-empty `--meeting`, `on-demand` requires non-empty `--query` (`query` = that text, trimmed); the flag on any other archetype ⇒ `INVALID_ARGS`. `query` is `null` otherwise.
- `steps` = merged `dispatch_to` of `anatomy/playbooks/surface/<A>/` (core first, then plugin contributors).
- `routes` = enabled plugins routing `surface` (`anatomy/plugins.md`, byte order by plugin), minus skills already in `steps` (run once).
- `morning-briefing` only: `note` = day note path; `status: "skipped (idempotent)"` (briefing block already non-empty; `--force` overrides) ⇒ `steps` and `routes` empty, stop, write nothing. Other archetypes: `note: null`, always `status: "ok"`, `--force` irrelevant.
- Read-only. Exit 1: `PLAYBOOK_NOT_FOUND`, `INVALID_PLAYBOOK` (entry not ending `-summarize`), `INVALID_REGISTRY` (malformed `plugins.md`; nothing runs), `INVALID_BRIEFING`, `INVALID_ENCODING`, `INVALID_ARGS` (also unknown archetype).

## Run: `morning-briefing`

1. `plan`; skipped ⇒ stop.
2. Ensure the note: run `gilberto-capability-journey-daily-link-day --date=<date>`. Failure or missing ⇒ stop (the note must exist for `write`).
3. For each step, in order, run the skill `<skill>` with `--since=<since> --until=<until>`. It is read-only and returns text. Skill missing or failing ⇒ that part is `_<skill> unavailable_`; continue.
4. For each route, in order, run `/<skill> morning-briefing --date=<date> --since=<since> --until=<until>`; its output is one more part, appended after the core parts. Missing or failing ⇒ `_<skill> unavailable_`.
5. Compose ONE Markdown narrative: facts only from step/route outputs, wikilinks exactly as returned, no invention, no headings above `###`. A part with nothing to report contributes nothing; every part empty ⇒ the body is `_nothing new_`.
6. Write the body to a temp file, then `python3 script.py write --date=<date> --body=<file>`. Delete the temp file.

No ACT follow-up: unattended, never ask.

## Run: `weekly`, `pre-meeting`, `on-demand`

Never create or edit the day note, never call `write`, no idempotent skip.

1. `plan` with the archetype flags.
2. For each step, in order, run `<skill> --since=<since> --until=<until>` (read-only, returns text). Missing or failing ⇒ `_<skill> unavailable_`; continue.
3. For each route, in order, run `/<skill> <archetype> --date=<date> --since=<since> --until=<until>` plus `--query=<query>` when `query` is not null; its output is one more part after the core parts. Missing or failing ⇒ `_<skill> unavailable_`.
4. Compose ONE Markdown narrative and return it to the user (do not write it anywhere): facts only from step/route outputs, wikilinks exactly as returned, no invention, no headings above `###`.
   - `weekly`: every part, all empty ⇒ `_nothing new_`.
   - `pre-meeting` / `on-demand`: keep only the parts relevant to `query`; nothing relevant ⇒ `_nothing on <query>_`.
5. ACT follow-up: see `## ACT follow-up`.

## ACT follow-up

Interactive runs only (a user in the conversation). Unattended ⇒ never offer, never ask, when any env signal is set: `GILBERTO_HOOK=1` (SessionEnd hook), `GILBERTO_UNATTENDED=1` (set by the launchd plists). No offer when the narrative is `_nothing new_` or `_nothing on <query>_`, or on an error exit (`plan` exit 1). `gilberto-process-act` not installed ⇒ omit the offer silently.

- Otherwise end with exactly one line: "Want to act on this? Tell me the action and I'll hand it to `/gilberto-process-act`." — after the narrative, never inside it; the narrative stays unchanged.
- The user states an action ⇒ build the intention from their words and hand over to `/gilberto-process-act` (its `plan`, the explicit `yes`, `run`); never propose an intention yourself, no confirmation bypass. Here: never dispatch a utility, never write `## Actions`.
- Ignored or declined ⇒ nothing runs, nothing is written.

## `write` (`morning-briefing` only)

`python3 script.py write --date=YYYY-MM-DD --body=<file>`. Replaces the content between `<!-- gilberto:briefing -->` and `<!-- /gilberto:briefing -->` under `## Briefing` (block inserted at section end; section + block appended when missing) and bumps frontmatter `updated`. All other bytes stay; atomic, rolled back on failure. Exit 1: `NOTE_NOT_FOUND` (nothing written), `INVALID_BRIEFING` (unpaired/duplicate markers), `INVALID_ENCODING`, `INVALID_ARGS` (bad `--date`, unknown flag, unreadable/empty `--body`, body containing the markers), `WRITE_FAILED`.

## Cadences

`activate.py` reads `morning-briefing: HH:MM` from `anatomy/preferences.md > ## Cadences` (default `07:00`; missing/invalid ⇒ default, logged to stderr) and rewrites the plist `StartCalendarInterval` when it differs → `{status: rescheduled, time}`; plist then reloaded (`bootout` + `bootstrap`) only when loaded. Run by the job itself (`XPC_SERVICE_NAME` = label) ⇒ reload skipped, `reload: deferred`, applies next load. Equal ⇒ plist untouched. Foreign/unreadable plist ⇒ `INVALID_PLIST` (exit 1, plist untouched).
