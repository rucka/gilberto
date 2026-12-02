---
event: "morning-briefing"
triggers: [{"event": "morning-briefing"}]
dispatch_to: ["gilberto-capability-intelligence-summarize"]
silence_learned: []
---

# Morning Briefing

SURFACE playbook for the 07:00 briefing. `gilberto-process-surface morning-briefing` ensures today's daily note, runs `dispatch_to` in order with `--since` (yesterday) `--until` (today), composes one narrative and writes it into `## Briefing`.
