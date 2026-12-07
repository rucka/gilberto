---
name: gilberto-process-act
description: ACT step — turn a structured intention `{id, action, utility, params}` into a planned action, wait for the user's explicit `yes` (unless an opt-in auto-confirm rule in `anatomy/preferences.md` matches), then dispatch to the named utility and trace the outcome (executed/declined/failed) in the day note `## Actions`. Use before any consequential action; confirmation is the default.
---

# gilberto-process-act

ACT step. You converse; `script.py` does every filesystem action and the dispatch — never reimplement it, never run a utility yourself.

## Run

1. Build the intention JSON `{"id": "<unique>", "action": "<short label>", "utility": "utility-<name>", "params": {"<k>": <str|number|bool>}}`.
2. `python3 script.py plan --intention='<json>'` → `{status: "planned", plan: {id, action, utility, params, effect, confirmation, rule?}}`. Executes and writes nothing (params named like secret/token/key/pass/auth are shown as `***`). `confirmation: required` ⇒ show the plan and ask for an explicit `yes`; `confirmation: auto` (+ `rule`, e.g. `soglie: utility-x/send`) ⇒ show the plan, no question needed.
3. `python3 script.py run --intention='<json>' --confirmed=<answer>` with the user's literal answer. Only exactly `yes` executes; anything else (incl. empty, or no confirmation channel) ⇒ `declined`, nothing executes, even when a rule matches (an explicit answer always wins). Omitting `--confirmed` ⇒ executes only when an auto-confirm rule matches, else `CONFIRMATION_REQUIRED`. Never pass `yes` the user did not give; never bypass.

Surface the stdout JSON `{status, written, skipped, errors, result?}` as-is; prose on stderr.

## Contract

- Dispatch: `<skills>/<utility>/script.py` (`utility-*` / `connector-*`), params → `--k=v` (`true` → `--k`, `false` omitted), 300 s timeout, JSON stdout. Failure = non-zero exit, `errors` in the JSON, bad JSON, or timeout.
- Trace: `<!-- gilberto:actions -->` block under `## Actions` of `journey/YYYY/MM/<date>.md` (section/block added when missing, rest byte-stable); day note ensured first via `gilberto-capability-journey-daily-link-day`. Line: `- HH:MM <action> — <status> — <utility>` (+ ` — error: <code>` when failed) + hidden `<!-- id:<id> -->`. No params in the trace.
- Idempotent by `id`: id already traced in any journey day note ⇒ `skipped`, utility not run again (a corrupt note — non-UTF8 or unpaired markers — still counts when it carries the id; one without it is ignored).
- Outcomes: `ok` (executed, `result` = utility JSON) · `declined` · `skipped` · errors (exit 1): `INVALID_ARGS`, `INVALID_INTENTION`, `UTILITY_NOT_FOUND`, `CONFIRMATION_REQUIRED` (nothing written, nothing run); `INVALID_ENCODING` / `INVALID_INDEX` / `STEP_MISSING` / link-day's own error (day note problem, action not executed); `UTILITY_FAILED` (traced `failed`, `error` code); `TRACE_WRITE_FAILED` (action already ran: `status` and `result` are in the error — report loudly, never re-run).
- Slack send (`utility: utility-slack-send`, `params: {channel, text, thread?}`): `channel`/`text` non-empty strings, `text` ≤ 40000 chars, else `INVALID_INTENTION`. Plan effect `posts to Slack`, text preview cut at 200 chars. `rate-limit` retried via `_lib.connector.retry` (3 attempts, backoff 0.5 s); `auth`/`not-found`/`provider`/`profile-unresolved`/timeout never retried (traced `failed` + code, `UTILITY_FAILED`). Executed trace adds ` — ref: <permalink|ts>`, never the token. `GILBERTO_UNATTENDED=1` ⇒ no call, `guard_write` appends a pending task to `journey/tasks.md`, status `pending`, no day-note trace.
- Gmail draft (`utility: utility-gmail-write`, `action: draft`, `params: {to, subject, body, cc?, bcc?}`): draft only, never sent (other action ⇒ `INVALID_INTENTION`). `to`/`cc`/`bcc` strings containing `@`, no control chars; `subject` string, no control chars; `body` non-empty, ≤ 100000 chars. Plan effect `creates Gmail draft (not sent)`, body preview cut at 200 chars. Retry as Slack. Executed trace adds ` — ref: <draft id>`; recipients, subject, body and token never traced. `GILBERTO_UNATTENDED=1` ⇒ no call, pending task `gmail:<profile> draft — <to> <subject>` (no body), status `pending`.
- Auto-confirm rules (opt-in allowlist, default confirm-always), read from `anatomy/preferences.md` on `plan` and on `run` without `--confirmed`:
  - `## Thresholds` (or `## Soglie`): `- act-auto-confirm: <utility>[/<action>]`; `## Silence`: `- act:<utility>[/<action>]`. Bullet optional, indentation/CRLF tolerated, a backticked rule may be followed by a comment (``- `act:utility-x` — why``).
  - Match exact on `utility` (`utility-*`/`connector-*`), and on `action` when given (`[A-Za-z0-9][\w.-]{0,79}`); no wildcards. First match in file order is reported.
  - Fail closed: missing/non-UTF-8 file, rule in another section, empty/glob/invalid selector ⇒ rule ignored, warning on stderr, confirmation required.
  - Trace appends ` — auto: thresholds|soglie|silence` (source only, never the rule text or params). Failure path unchanged (`failed`, `UTILITY_FAILED`). `GILBERTO_UNATTENDED=1` guard for Slack/Gmail still wins (pending task, no call).
  - Write a rule only on the user's explicit instruction; never add, infer or learn one yourself.
- Out of scope: sending email, Calendar actions, auto-learning of rules, numeric risk thresholds, concrete utilities.

## Example: Gmail draft

```bash
python3 script.py plan --intention='{"id":"mail-2026-12-07","action":"draft","utility":"utility-gmail-write","params":{"to":"bob@example.com","subject":"Hi","body":"Hello…"}}'
python3 script.py run  --intention='<same json>' --confirmed=yes
```

## Example: Slack send

```bash
python3 script.py plan --intention='{"id":"digest-2026-12-03","action":"send","utility":"utility-slack-send","params":{"channel":"#team","text":"Weekly digest…"}}'
python3 script.py run  --intention='<same json>' --confirmed=yes
```
