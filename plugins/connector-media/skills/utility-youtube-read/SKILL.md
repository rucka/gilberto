---
name: utility-youtube-read
description: Read a YouTube video's caption transcript by URL and write it as clean Markdown (no timestamps/duplicate cue lines) to `$GILBERTO_ROOT/_ingest/<slug>.md` with canonical frontmatter. Captions only (pinned `yt-dlp`, no media download); idempotent, atomic; use when a process needs a video source captured into the ingest inbox.
---

# utility-youtube-read

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --url=<youtube url> [--profile=<p>] [--lang=<code>] [--force]
```

Vault root: `$GILBERTO_ROOT`. Surface stdout JSON as-is; prose on stderr. ADR-0003 utility contract (`_lib/connector`); routed by `gilberto-capability-fetch` for `provider: youtube` when this plugin's `skills/` dir is in `$GILBERTO_UTILITY_PATH`.

- Requires `yt-dlp` pinned in `plugins/connector-media/requirements.txt` (`pip install -r`), found next to the Python interpreter or on `PATH`; run as subprocess, `--skip-download --write-subs --write-auto-subs --sub-format vtt` only. Its payload never leaves the utility.
- Needs core `_lib`: `$GILBERTO_CORE_SKILLS` (set by `gilberto-capability-fetch`), else the sibling `plugins/gilberto-core/skills`; absent → `provider`.
- URL: `_lib/url_validate`, then host allowlist (`youtube.com` + subdomains, `youtu.be`), before any call. Forms: `watch?v=`, `youtu.be/`, `shorts/`, `embed/`, `live/` → canonical `https://www.youtube.com/watch?v=<id>` (the `source`).
- Captions: language = `--lang`, else video default, else `en`; manual captions preferred over auto for that language. No captions → `not-found` (`reason: no-captions`); no Whisper fallback.
- Output `_ingest/<slug>.md` (slug = ASCII-folded title, else video id; collision with a different source → `-2`, `-3`, …): frontmatter `type` (`intelligence-source`), `source`, `created`, `source_profile` (`youtube:<p>`, `<p>` default `default`; `youtube:<p>` also accepted), `title`; body `# title` + transcript.
- stdout success: `{"items":[{"id":"<video id>","path":"_ingest/<slug>.md"}]}`; already read → `{"items":[]}`, no write.
- State: `_ingest/.youtube-read/_state.json` (`{source: {fetched: [ids]}}`); missing/corrupt → empty. `--force` rewrites the file (`created` kept) and re-emits.
- Errors (exit 1, nothing written, stdout `{"errors":[{"code", ...}]}`): `auth` (age-gated/sign-in), `rate-limit` (HTTP 429), `not-found` (private/removed/no captions), `provider` (invalid or non-YouTube URL, `yt-dlp` missing/failing, `_ingest/` missing, bad args). Rate-limit and transient failures retry with backoff (3 attempts).
- Writes only inside `$GILBERTO_ROOT/_ingest/` (file + state), atomically; no secrets.
