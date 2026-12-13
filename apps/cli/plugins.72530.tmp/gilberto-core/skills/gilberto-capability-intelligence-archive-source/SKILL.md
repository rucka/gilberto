---
name: gilberto-capability-intelligence-archive-source
description: Keep the original of an intelligence entity — copy a vault file to `intelligence/<topic>/<source>/_sources/<entity>.<ext>` or record a reference (URL, media path) — and link it from the entity's `original` frontmatter. Idempotent, copy never move. Use after archiving an entity to keep its source reopenable.
---

# gilberto-capability-intelligence-archive-source

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --topic=<topic> --source=<source> --entity=<entity> (--file=<abs path in vault> | --ref=<url|abs path>)
```

Vault root: `$GILBERTO_ROOT`. Surface the stdout JSON `{status, written, skipped, errors}` as-is; prose is on stderr.

- Slugs (topic, source, entity): `^[a-z0-9][a-z0-9-]{0,63}$` → else `INVALID_SLUG`; topic `_uncategorized` allowed. Exactly one of `--file` / `--ref`, else `INVALID_ARGS`.
- Entity = `intelligence/<t>/<s>/<e>.md` or promoted `<t>/<s>/<e>/<e>.md`; missing → `ENTITY_NOT_FOUND`, nothing written.
- `--file` (non-media): absolute, real path inside `$GILBERTO_ROOT` (symlink escape included), regular file → else `INVALID_PATH`. Extension lowercased, `^[a-z0-9]{1,10}$` → else `INVALID_ARGS`. Bytes copied unchanged (source kept) to `intelligence/<t>/<s>/_sources/<e>.<ext>` (promoted entity: still under `<t>/<s>/`); entity gets `original: "[[intelligence/<t>/<s>/_sources/<e>.<ext>]]"`.
- `--ref`: `http(s)` URL or absolute path string, never opened; nothing copied; entity gets `original: <ref>`. `--file` with media extension (`mp4 mov mkv webm m4a mp3 wav`) is treated as `--ref`. Non-http(s) URL or relative path → `INVALID_ARGS`.
- Only `original` and `updated` change on the entity; the rest stays byte-identical.
- Same input again: `skipped (idempotent)`. Destination with different sha256, or entity `original` different: `CONFLICT`, no overwrite.
- Copy and entity rewrite are one rollback unit (entity written last); failure → `WRITE_FAILED`, vault unchanged.
- `_sources/` is never listed by `gilberto-capability-intelligence-refresh-index`; `gilberto-capability-intelligence-archive` ignores `original` when comparing for idempotence.
