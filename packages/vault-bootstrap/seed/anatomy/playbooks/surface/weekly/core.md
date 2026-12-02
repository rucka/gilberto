---
event: "weekly"
triggers: [{"event": "weekly"}]
dispatch_to: ["gilberto-capability-intelligence-summarize"]
silence_learned: []
---

# Weekly

SURFACE playbook, on demand. `gilberto-process-surface weekly` runs `dispatch_to` in order with `--since` (6 days before) `--until` (today) and returns one narrative of the week. Never writes the vault.
