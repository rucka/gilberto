---
name: utility-video-transcript
description: Transcribe a local video/audio file (mp4 mov mkv webm m4a mp3 wav) with local Whisper (pinned `faster-whisper`, CPU, no cloud) and write it as Markdown to `$GILBERTO_ROOT/_ingest/<slug>.md` with canonical frontmatter. On-demand only (not routed by capability-fetch); idempotent by file sha256, atomic; use when an offline recording must be captured into the ingest inbox.
---

# utility-video-transcript

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --file=<path> [--profile=<p>] [--lang=<code>] [--model=<m>] [--force]
```

Vault root: `$GILBERTO_ROOT`. Surface stdout JSON as-is; prose on stderr. ADR-0003 utility contract (`_lib/connector`); invoked on demand, not routed by `gilberto-capability-fetch` (no URL accepted).

- Requires `faster-whisper` pinned in `plugins/connector-media/requirements.txt` (`pip install -r`); bundled decoder, no system ffmpeg. Local only: no cloud API, no secrets. Shared module `skills/_media/whisper.py`; its payload never leaves the utility.
- Needs core `_lib`: `$GILBERTO_CORE_SKILLS`, else the sibling `plugins/gilberto-core/skills`; absent → `provider`.
- `--file` extension allowlist: `mp4 mov mkv webm m4a mp3 wav` (case-insensitive). `--model` = `tiny|base|small|medium|large-v3` (default `base`); `--lang` else auto-detect. Long files are unbounded here (no fetch timeout).
- Output `_ingest/<slug>.md` (slug = ASCII-folded file stem; collision with a different source → `-2`, `-3`, …): frontmatter `type` (`intelligence-source`), `source` (absolute path), `created`, `source_profile` (`local:<p>`, `<p>` default `default`), `title` (file stem), `transcript` (`whisper:<model>`); body `# title` + transcript.
- stdout success: `{"items":[{"id":"<sha256>","path":"_ingest/<slug>.md"}]}`; hash already done → `{"items":[]}`, no write.
- State: `_ingest/.video-transcript/_state.json` (`{"local": {fetched: [sha256]}}`, keyed by content hash so moves/renames stay idempotent); missing/corrupt → empty. `--force` rewrites the note (`created` kept).
- Errors (exit 1, nothing written, stdout `{"errors":[{"code", ...}]}`): `not-found` (file missing, directory, unreadable), `provider` with `reason`: `unsupported-extension`, `bad-model`, `whisper-missing`, `model-unavailable` (first run offline), `transcribe-failed`, `empty-transcript`, `_ingest/ missing`, bad args.
- Media is only read; writes only inside `$GILBERTO_ROOT/_ingest/` (note + state), atomically.
- Upgrade `faster-whisper`: bump the exact version in `plugins/connector-media/requirements.txt` → `pip install -r plugins/connector-media/requirements.txt` → run the skill tests (`pnpm --filter @gilberto/skill-tests test`) → smoke a local mp4. The model is cached in the default Hugging Face cache (outside the vault).
