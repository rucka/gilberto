---
event: "on-demand"
triggers: [{"event": "on-demand"}]
dispatch_to: ["gilberto-capability-intelligence-summarize"]
silence_learned: []
---

# On-demand

SURFACE playbook, on demand. `gilberto-process-surface on-demand --query=<text>` runs `dispatch_to` in order with `--since` (29 days before) `--until` (today) and returns one narrative of the parts relevant to the query. Never writes the vault.
