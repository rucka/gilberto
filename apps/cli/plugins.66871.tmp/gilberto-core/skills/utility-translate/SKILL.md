---
name: utility-translate
description: Translate content into a target language (en, it, ...) keeping URLs, emails, `[[wikilinks]]`, `@mentions` and code spans verbatim. Script extracts and verifies protected spans; the agent does the translation. Read-only; use when ACT or a process must send content in the recipient's language.
---

# utility-translate

Flow `extract → agent translate → verify`. Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" extract --to=<lang> [--from=<lang>] [--text=<text>]   # stdin when --text absent
python3 "$(dirname "$0")/script.py" verify  --to=<lang> [--text=<original>] --translated=<translated>
```

1. `extract` → stdout `{status:"ok", text, protected:[{kind,text,start,end}], from, to}`. `kind` ∈ `code|wikilink|url|email|mention`. `from` is `auto` when `--from` is absent (agent detects the source language).
2. **Agent translation** (not a script/LLM call): translate `text` into `to`. Keep every `protected[].text` verbatim (any order, same count); never add or drop facts; keep Markdown structure; numbers and dates follow target-language conventions. Text already in `to` → return unchanged.
3. `verify` with the original and the translation → `{status:"ok", text:<translated>, protected, to}`. Mismatch → exit 1 `PROTECTED_SPAN_LOST` with `missing:[...]`: fix and re-verify; never return unverified text.

- Language codes: BCP 47 shape (`it`, `en`, `pt-BR`, `zh-Hant`), case-insensitive, emitted lowercase. No language list is enforced: the agent decides whether it can translate.
- Errors (exit 1, stdout `{status:"error", errors:[{code}]}`): `INVALID_ARGS` (missing `--to`, empty/whitespace, > 100000 bytes, unknown command/flag, `verify` without `--translated`), `INVALID_LANG`, `INVALID_ENCODING` (non-UTF-8), `PROTECTED_SPAN_LOST`.
- Out of scope: detection tuning (the agent detects the source). Read-only: never writes the vault, no network, stdlib only.

## Sample

Input (`extract.text`, `--to=it`):

```text
Task done: see https://example.com/a?b=1, ping @gianluca, note [[projects/x|X]], run `make test` for 42.5 items.
```

Translated by the agent, accepted by `verify`:

```text
Fatto: vedi https://example.com/a?b=1, avvisa @gianluca, nota [[projects/x|X]], esegui `make test` per 42,5 elementi.
```

Rejected (link lost): `Fatto: avvisa @gianluca …` → `PROTECTED_SPAN_LOST`, `missing: ["https://example.com/a?b=1"]`.
