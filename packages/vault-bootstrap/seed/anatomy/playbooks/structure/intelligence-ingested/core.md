---
event: "intelligence-ingested"
triggers: [{"event": "intelligence-ingested"}]
dispatch_to: ["gilberto-capability-intelligence-archive", "gilberto-capability-intelligence-archive-source", "gilberto-capability-intelligence-refresh-index"]
silence_learned: []
---

# Intelligence Ingested

STRUCTURE playbook for an item archived flat at `intelligence/<name>` by ingest. `gilberto-process-structure` runs `dispatch_to` in order: archive the entity, keep its original, refresh the index (once per run).
