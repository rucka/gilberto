---
name: gilberto-capability-journey-agenda
description: Reconcile a complete day of normalized calendar events in the root Journey note.
---

# Refresh Journey events

On explicit refresh, the calendar reader calls `script.py`'s `reconcile(root, day, calendar, source_profile, items)` with a complete, chronological snapshot. Never pass partial results. A complete empty list removes that source's rows.

The writer creates missing notes from the day template and updates the matching block under `## Agenda` → `### Events`. Keep manual entries outside managed markers. If the writer rejects an edited block, preserve the note and surface the error.
