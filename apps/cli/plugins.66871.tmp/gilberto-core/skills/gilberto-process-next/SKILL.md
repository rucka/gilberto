---
name: gilberto-process-next
description: NEXT step — `/gilberto-process-next` returns ranked next-step options from open tasks (`journey/tasks.md`), open todos in the last 7 day notes and pending EVOLVE proposals, and lets the user pick one. Read-only, on demand (also run by the SessionStart hook). Use to know the highest-leverage next step across pillars.
---

# gilberto-process-next

NEXT step. `script.py` reads and scores; you present and let the user pick. Never write in the vault, never use the network, never execute the picked step (execution is `gilberto-process-act`, on explicit confirmation).

## Run

1. `python3 script.py rank [--date=YYYY-MM-DD] [--limit=N]` → `{status, date, window: {since, until}, options: [{rank, id, source, text, score}]}`. `date` default today (local), window = date-6..date, `limit` default 5 (integer ≥ 1). Error (exit 1) ⇒ surface `errors[].code` and stop.
2. `options` empty ⇒ say `_nothing pending_` and stop.
3. Show the options as a numbered list in `rank` order: `text` as returned (wikilinks untouched), `source` in brackets. No invention, no reordering.
4. Ask the user to pick one (number) or none. Picked ⇒ state it as the next step; if it maps to an ACT intention, offer `/gilberto-process-act plan`. Nothing is run for the user.

## Scoring

Higher first; ties by source, then `id` (`<path>:<line>`). `recency` = 7 − age in days (today = 7, window edge = 1).

| source | origin | score |
| --- | --- | --- |
| `task` | open `- [ ]` in `journey/tasks.md` | 50; `pending confirmation:` prefix 70 |
| `review` | pending EVOLVE proposal in a day note's `gilberto:evolve` block | 60 + recency |
| `journey` | open `- [ ]` in a day note, outside the evolve block | 40 + recency |

Checked items are ignored. Missing `tasks.md` or day notes are fine. Errors: `INVALID_ARGS` (bad `--date`/`--limit`, unknown flag), `INVALID_ENCODING` (non-UTF-8 note), `INVALID_PATH` (`GILBERTO_ROOT` unset). Root scope only; no CLI command.
