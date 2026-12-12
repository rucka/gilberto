---
name: gilberto-capability-journey-agenda
description: Reconcile a complete day of normalized calendar events in the root Journey note.
---

# Refresh Journey events

Run `utility-google-read` or `utility-caldav-read` with `--refresh` on explicit request. Let the reader resolve the profile and finish the entire read. Never reconstruct a snapshot from chat, partial results or the fetch cache.

The reader calls `reconcile(root, day, calendar, source_profile, items)` in `script.py` with occurrences in chronological order. Each item has a stable occurrence ID in `id` and `markdown` containing a single-line title. Its frontmatter carries type `calendar-event`, the requested day in `created`, the calendar in `source`, `source_profile`, `all_day`, and local `start` and `end` timestamps or all-day dates.

Journey creates missing `journey/YYYY/MM/YYYY-MM-DD.md` notes from the day template. A complete empty snapshot clears only that profile and calendar's entries under **Agenda → Events** for that day.

Keep manual entries outside paired `gilberto:agenda` comments. If markers or managed text are damaged, preserve the note, report the error and restore the managed block from a known good copy before retrying.
