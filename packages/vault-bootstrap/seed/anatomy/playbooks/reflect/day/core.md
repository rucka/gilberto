---
event: "day"
triggers: [{"event": "day"}]
dispatch_to: ["gilberto-capability-journey-daily-link-day", "gilberto-capability-intelligence-summarize", "gilberto-capability-intelligence-distill", "gilberto-capability-anatomy-evolution-check"]
silence_learned: []
---

# Reflect Day

REFLECT playbook for the day. `gilberto-process-reflect day` ensures the day note, summarizes and distills the day's intelligence, writes the narrative into `## Summary`, then runs the EVOLVE check.
