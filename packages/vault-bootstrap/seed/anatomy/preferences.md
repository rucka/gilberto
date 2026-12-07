---
type: anatomy-preferences
created: '{{DATE}}'
updated: '{{DATE}}'
---

# Preferences

## Silence

Quiet hours and do-not-disturb windows.

- Rule line format `act:<utility>[/<action>]` — learned silence: `gilberto-process-act` runs a matching intention without asking (exact match, no wildcards). Add only on explicit user instruction.

## Thresholds

Limits that trigger a notification or a proposal.

- `ingest-confidence: 0.7` — min classification confidence (0..1) to file a drop from `_ingest/`; below it a proposal waits for confirmation.
- `index-max-entries: 200` — max entity links per index block; above it the index splits into source/bucket sub-indexes.
- `topic-stale-days: 30` — days without activity after which an intelligence topic is listed as stale in the pillar state block.
- `evolve-min-pattern-frequency: 3` — min occurrences of a pattern (tag, source host, flat items) before evolution-check proposes a topic, source or playbook.
- `evolve-lookback-days: 7` — days back in which an accept/reject tick in a daily note is still read by evolution-check.
- Rule line format `act-auto-confirm: <utility>[/<action>]` — `gilberto-process-act` runs a matching intention without asking (opt-in, exact match, no wildcards; repeat the line per rule). None by default: every action is confirmed.

## Cadences

How often recurring processes run. Daily jobs: `key: HH:MM` (24h), applied to the launchd job on the next activation.

- `morning-briefing: 07:00` — daily time of the morning-briefing job.
- `reflect-day: 22:00` — daily time of the reflect-day job.

## Integrations

Global on/off switches per connector. Non-secret only.
