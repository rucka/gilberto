---
type: anatomy-preferences
created: '{{DATE}}'
updated: '{{DATE}}'
---

# Preferences

## Silence

Quiet hours and do-not-disturb windows.

## Thresholds

Limits that trigger a notification or a proposal.

- `ingest-confidence: 0.7` — min classification confidence (0..1) to file a drop from `_ingest/`; below it a proposal waits for confirmation.
- `index-max-entries: 200` — max entity links per index block; above it the index splits into source/bucket sub-indexes.
- `topic-stale-days: 30` — days without activity after which an intelligence topic is listed as stale in the pillar state block.

## Cadences

How often recurring processes run.

## Integrations

Global on/off switches per connector. Non-secret only.
