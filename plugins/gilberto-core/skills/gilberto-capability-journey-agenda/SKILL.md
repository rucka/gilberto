---
name: gilberto-capability-journey-agenda
description: Reconcile a complete day of normalized calendar events in the root Journey note. Used by explicit calendar refreshes.
---

# Reconcile a daily agenda

For Google Calendar, invoke `utility-google-read` with `--refresh`. Let the connector select the profile, authorize the read and finish every page. Never reconstruct a snapshot from chat, a partial response or the fetch cache.

The connector calls `reconcile(root, profile, calendar, day, zone, items)` in `script.py`. Each item has a stable occurrence `id` and normalized `markdown` with calendar, source, source profile, title, start, end and all-day flag. An empty successful snapshot clears that calendar's managed events for the day.

The root note lives at `journey/YYYY/MM/YYYY-MM-DD.md`. A missing note uses the day template. In **Agenda → Events**, each generated bullet has paired `gilberto:agenda` comments. Keep manual entries outside those pairs. Preserve both comments when editing the surrounding note. If markers are damaged, restore them from a known good copy and retry. Never delete unrelated rows to force a refresh.
