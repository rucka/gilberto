---
name: gilberto-process-act
description: ACT step — turn a structured intention `{id, action, utility, params}` into a planned action, wait for the user's explicit `yes`, then dispatch to the named utility and trace the outcome (executed/declined/failed) in the day note `## Actions`. Use before any consequential action; confirmation is mandatory.
---

# gilberto-process-act

ACT step. You converse; `script.py` does every filesystem action and the dispatch — never reimplement it, never run a utility yourself.

## Run

1. Build the intention JSON `{"id": "<unique>", "action": "<short label>", "utility": "utility-<name>", "params": {"<k>": <str|number|bool>}}`.
2. `python3 script.py plan --intention='<json>'` → `{status: "planned", plan: {id, action, utility, params, effect}}`. Executes and writes nothing (params named like secret/token/key/pass/auth are shown as `***`). Show the plan to the user and ask for an explicit `yes`.
3. `python3 script.py run --intention='<json>' --confirmed=<answer>` with the user's literal answer. Only exactly `yes` executes; anything else (incl. empty, or no confirmation channel) ⇒ `declined`, nothing executes. Omitting `--confirmed` ⇒ `CONFIRMATION_REQUIRED`. Never pass `yes` the user did not give; never bypass.

Surface the stdout JSON `{status, written, skipped, errors, result?}` as-is; prose on stderr.

## Contract

- Dispatch: `<skills>/<utility>/script.py` (`utility-*` / `connector-*`), params → `--k=v` (`true` → `--k`, `false` omitted), 300 s timeout, JSON stdout. Failure = non-zero exit, `errors` in the JSON, bad JSON, or timeout.
- Trace: `<!-- gilberto:actions -->` block under `## Actions` of `journey/YYYY/MM/<date>.md` (section/block added when missing, rest byte-stable); day note ensured first via `gilberto-capability-journey-daily-link-day`. Line: `- HH:MM <action> — <status> — <utility>` (+ ` — error: <code>` when failed) + hidden `<!-- id:<id> -->`. No params in the trace.
- Idempotent by `id`: id already traced in any journey day note ⇒ `skipped`, utility not run again (a corrupt note — non-UTF8 or unpaired markers — still counts when it carries the id; one without it is ignored).
- Outcomes: `ok` (executed, `result` = utility JSON) · `declined` · `skipped` · errors (exit 1): `INVALID_ARGS`, `INVALID_INTENTION`, `UTILITY_NOT_FOUND`, `CONFIRMATION_REQUIRED` (nothing written, nothing run); `INVALID_ENCODING` / `INVALID_INDEX` / `STEP_MISSING` / link-day's own error (day note problem, action not executed); `UTILITY_FAILED` (traced `failed`, `error` code); `TRACE_WRITE_FAILED` (action already ran: `status` and `result` are in the error — report loudly, never re-run).
- Out of scope: auto-approval thresholds, concrete utilities.
