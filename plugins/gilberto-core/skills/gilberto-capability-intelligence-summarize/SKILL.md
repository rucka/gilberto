---
name: gilberto-capability-intelligence-summarize
description: Narrative summary of the intelligence entities created or updated in a date window — deterministic select (script) + Markdown paragraphs per topic (agent), every entity cited as a wikilink. Read-only, returns text, never writes the vault. Use for briefings and day/period summaries.
---

# gilberto-capability-intelligence-summarize

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" [--since=YYYY-MM-DD] [--until=YYYY-MM-DD]
```

Vault root: `$GILBERTO_ROOT`. No args: window = today..today. Prose is on stderr; stdout is JSON:

```json
{"status": "ok|error", "window": {"since", "until"} | null,
 "topics": [{"topic", "sources": [{"source", "entities": [{"entity", "source", "link", "title", "type", "tags", "created", "updated"}]}]}],
 "skipped": [{"path", "reason"}], "errors": []}
```

- Window: ISO dates, inclusive; an entity is in when `since ≤ created ≤ until` or `since ≤ updated ≤ until`. Topic `_uncategorized` is reported as `Uncategorized`.
- Discovery = refresh-index rules (flat or promoted entities, same exclusions); topic index blocks are not parsed.
- Sort: topic/source codepoint; entities `updated` desc, then slug. `title` = frontmatter `title`, else first `# ` heading, else slug. `link` = `intelligence/<t>/<s>/<e>` (promoted: `<e>/<e>`).
- `skipped`: entity with missing/invalid `created`+`updated` or unparseable frontmatter (`INVALID_DATES`), non-UTF-8 (`INVALID_ENCODING`), unreadable file or pillar/topic/source directory (`UNREADABLE`, any OS read error; path is the file or `intelligence[/<t>[/<s>]]`); the run continues.
- Errors (exit 1, `window: null`, `topics: []`): `INVALID_ARGS` (bad date, `since > until`, unknown flag), `PILLAR_NOT_FOUND`, `INVALID_PATH`.

## Narrative (the agent's part)

1. Run the script. `status: error` → report the error code, stop.
2. `topics: []` → return exactly `_no new intelligence_`.
3. Read each cited entity note (vault path = `$GILBERTO_ROOT/<link>.md`).
4. Return Markdown: one paragraph per topic, in JSON order, headed by the topic name.
5. Cite every entity as `[[intelligence/<t>/<s>/<e>|<e>]]` (from `link`; promoted: `intelligence/<t>/<s>/<e>/<e>|<e>`).
6. Facts only from the entity notes; no outside knowledge, no invented claims, every claim tied to a cited entity.
7. Mention `skipped` entries only when non-empty, as a closing line.

Read-only: returns text. Never write to the vault — callers (surface, reflect) own `## Briefing` / `## Summary`.
