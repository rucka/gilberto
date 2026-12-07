---
event: "pre-meeting"
triggers: [{"event": "pre-meeting"}]
dispatch_to: ["gilberto-capability-intelligence-summarize"]
silence_learned: []
---

# Pre-meeting

SURFACE playbook, on demand. `gilberto-process-surface pre-meeting --meeting=<subject>` runs `dispatch_to` in order with `--since` (29 days before) `--until` (today) and returns one narrative of the parts relevant to the meeting. Never writes the vault.
