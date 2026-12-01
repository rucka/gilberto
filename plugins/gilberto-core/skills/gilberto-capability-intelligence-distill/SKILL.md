---
name: gilberto-capability-intelligence-distill
description: Distill the day's intelligence entities into linked claims, contradictions and todos; append the todos to `journey/tasks.md`. Agent extracts, `script.py` scans and validates/writes. Use from reflect to turn a day's lists into insights.
---

# gilberto-capability-intelligence-distill

Flow: `scan` → read each entity → build result → `apply`.

```bash
python3 "$(dirname "$0")/script.py" scan --date=<d>
python3 "$(dirname "$0")/script.py" apply --date=<d> < result.json
```

Vault root: `$GILBERTO_ROOT`. No `--date` ⇒ today. Surface stdout JSON as-is; prose is on stderr.

1. `scan`: stdout = `gilberto-capability-intelligence-summarize` select for window `d..d` (`{status, window, topics, skipped, errors}`); errors propagate (exit code too).
2. Read every scanned entity note (`link` = `intelligence/<topic>/<source>/<entity>`) and build:

```json
{"date": "<d>",
 "claims": [{"claim": "...", "links": ["<link>"]}],
 "contradictions": [{"a": "...", "b": "...", "links": ["<link>", "<link>"]}],
 "todos": [{"todo": "...", "link": "<link>"}]}
```

3. `apply` (result on stdin): validates, appends each todo as `- [ ] <todo> — [[<link>|<entity>]]` to `journey/tasks.md`; stdout `{status, date, claims, contradictions, todos, written, skipped, errors}`. Idempotent: an existing line is `skipped (idempotent)`. Missing `tasks.md` ⇒ created with `type: tasks` frontmatter. No todos ⇒ no write.

Rules:

- Facts only from entity notes; contradictions only among the day's scanned entities.
- Todos only explicit actions in entity text; single line, ≤ 200 chars.
- Every item links ≥ 1 scanned entity (links only from `scan`).
- Return the result JSON to the caller; the only write is `journey/tasks.md` (reflect owns `## Summary`).

Errors (JSON on stdout, exit 1): `INVALID_ARGS` (bad date / unknown flag), `INVALID_RESULT` (malformed JSON, keys other than `date, claims, contradictions, todos`, `date` ≠ `--date`, bad item shape, multiline or > 200-char todo), `INVALID_LINK` (link not among scanned entities; nothing written), `SCAN_FAILED`.

Out of scope: daily note, cross-day contradictions, task scope.
