---
name: utility-humanize
description: Polish a structured/tone-less text into natural language in the user's tone, keeping URLs, `[[wikilinks]]`, `@mentions`, code spans, numbers and dates verbatim. Script extracts and verifies protected spans; the agent does the polish. Read-only; use when ACT or a process emits messages that must read as the user wrote them.
---

# utility-humanize

Flow `extract → agent polish → verify`. Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" extract [--text=<text>]            # stdin when --text absent
python3 "$(dirname "$0")/script.py" verify  [--text=<original>] --polished=<polished>
```

1. `extract` → stdout `{status:"ok", text, protected:[{kind,text,start,end}], tone, tone_source}`. `kind` ∈ `code|wikilink|url|mention|date|number`.
2. **Agent polish** (not a script/LLM call): rewrite `text` in `tone` (`tone_source`: `preferences` | `default`). Keep every `protected[].text` verbatim (any order, same count); never add facts; text already natural → return unchanged.
3. `verify` with the original and the polished text → `{status:"ok", text: <polished>, protected}`. Mismatch → exit 1 `PROTECTED_SPAN_LOST` with `missing:[...]`: fix the polish and re-verify; never return unverified text.

- Tone: `$GILBERTO_ROOT/anatomy/preferences.md` → `## Tone` section. Absent file/section/root (or unreadable) → `neutral first-person`, never an error.
- Errors (exit 1, stdout `{status:"error", errors:[{code}]}`): `INVALID_ARGS` (empty/whitespace, > 100000 bytes, unknown command, `verify` without `--polished`), `INVALID_ENCODING` (non-UTF-8), `PROTECTED_SPAN_LOST`.
- Read-only: never writes the vault, no network, stdlib only.

## Before / after

Input (`extract.text`):

```text
Task done: see https://example.com/a?b=1, ping @gianluca, note [[projects/x|X]], run `make test` on 2026-12-03 for 42.5 items.
```

Polished by the agent (tone `neutral first-person`), accepted by `verify`:

```text
All done — I checked https://example.com/a?b=1 and pinged @gianluca. Notes are in [[projects/x|X]]; I ran `make test` on 2026-12-03 over 42.5 items.
```

Rejected (link lost): `All done — I pinged @gianluca …` → `PROTECTED_SPAN_LOST`, `missing: ["https://example.com/a?b=1"]`.
