---
name: gilberto-capability-pulse-summarize
description: Narrative summary of the pulse entities created or updated in a date window — deterministic select (script) + Markdown section per sub (agent), every entity cited as a wikilink; medical and `sensitive` entities redacted by the script. Read-only, returns text, never writes the vault. Use for briefings and day/period summaries.
---

# gilberto-capability-pulse-summarize

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" [--since=YYYY-MM-DD] [--until=YYYY-MM-DD]
```

Vault root: `$GILBERTO_ROOT`. No args: window = today..today. Prose is on stderr; stdout is JSON:

```json
{"status": "ok|error", "window": {"since", "until"} | null,
 "subs": [{"sub", "entities": [{"entity", "link", "title", "type", "tags", "created", "updated", "redacted"}]}],
 "skipped": [{"path", "reason"}], "errors": []}
```

- Window: ISO dates, inclusive; an entity is in when `since ≤ created ≤ until` or `since ≤ updated ≤ until`. Sub `_uncategorized` is reported as `Uncategorized`; a sub with no entity in window is omitted.
- Layout `pulse/<sub>/<entity>.md` (flat or promoted `<entity>/<entity>.md`); subs (wearable, medical, ratko, …) are discovered from the folder tree. Hidden, `_*` (incl. `_index.md`) and the sub note `<sub>/<sub>.md` are excluded; indexes are not parsed.
- Sort: sub codepoint; entities `updated` desc, then slug. `title` = frontmatter `title`, else first `# ` heading, else slug. `link` = `pulse/<sub>/<e>` (promoted: `<e>/<e>`).
- `redacted: true` ⇔ sub `medical` or tag `sensitive` (decided by the script). Redacted entries carry no body-derived data: `tags: []`, `title` = frontmatter `title` else slug (no heading fallback).
- `skipped`: entity with missing/invalid `created`+`updated` or unparseable frontmatter (`INVALID_DATES`), non-UTF-8 (`INVALID_ENCODING`), unreadable file or directory (`UNREADABLE`; path is the file or `pulse[/<sub>]`); the run continues.
- Errors (exit 1, `window: null`, `subs: []`): `INVALID_ARGS` (bad date, `since > until`, unknown flag), `PILLAR_NOT_FOUND`, `INVALID_PATH`.

## Narrative (the agent's part)

1. Run the script. `status: error` → report the error code, stop.
2. `subs: []` → return exactly `_no new pulse_`.
3. Read each cited entity note (vault path = `$GILBERTO_ROOT/<link>.md`) **except** `redacted: true` ones: never open them.
4. Return Markdown: one section per sub, in JSON order, headed by the sub name.
5. Cite every entity as `[[pulse/<s>/<e>|<e>]]` (from `link`; promoted: `pulse/<s>/<e>/<e>|<e>`).
6. Facts only from non-redacted entity notes; no outside knowledge, no invented claims, every claim tied to a cited entity.
7. Redacted entity: list only title, type, dates and link. Never quote or paraphrase its body, never interpret, never advise.
8. Mention `skipped` entries only when non-empty, as a closing line.

Read-only: returns text. Never write to the vault — callers (surface) own `## Briefing`.
