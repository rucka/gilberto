---
name: gilberto-process-capture
description: CAPTURE step on PreCompact — snapshot the session's observations (decisions, facts learned, open todos, ideas) into today's day note `## Journal`. Invoked as `/gilberto-process-capture <transcript_path>` by the `gilberto.pre-compact` hook, or manually. Use to save session knowledge before compaction.
---

# gilberto-process-capture

CAPTURE step. You distil observations; `script.py` does every filesystem action (transcript read, day note via `gilberto-capability-journey-daily-link-day`, cursor) — never reimplement it, never write in the vault yourself.

## Run

1. `python3 script.py read <transcript_path>` (no path ⇒ run it without arg) → `{status, session, text, to, truncated}`. `status: skipped` (`no transcript` / `idempotent`) ⇒ surface it and stop, exit 0. Error (`NOT_FOUND`) ⇒ surface and stop.
2. From `text` (user/assistant turns only, newest kept) write one-line observations: decisions, facts learned, open todos, ideas. Wikilink an entity only when its vault path exists. Never copy the transcript verbatim. Save them one per line in a temp file (outside the vault). Nothing worth keeping ⇒ no file.
3. `python3 script.py write --transcript=<transcript_path> --to=<to> [--observations-file=<file>]` → `{status, written, skipped, errors}`. Surface it as-is.

Outcomes: `ok` (block `<!-- gilberto:capture:<session> -->` in `## Journal` of the day note gets a new `### HH:MM` entry; cursor `journey/.capture.json` advanced in the same transaction) · no observations ⇒ only the cursor advances, day note untouched · `skipped` (`locked`: another capture runs, cursor unchanged so the next compaction catches up) · `error` (`INVALID_INDEX` unpaired/duplicate markers · `INVALID_ENCODING` · `STEP_MISSING` link-day not installed · link-day's own error · `WRITE_FAILED` rolled back): nothing written.

Transcript is read-only and local. A transcript shorter than the cursor restarts from line 0. Root scope only.
