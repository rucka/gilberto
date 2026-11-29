---
name: utility-youtube-read
description: Read a YouTube video's caption transcript by URL and write it as clean Markdown (no timestamps/duplicate cue lines) to `$GILBERTO_ROOT/_ingest/<slug>.md` with canonical frontmatter. Captions preferred; local Whisper (`faster-whisper`) fallback when none; idempotent, atomic; use when a process needs a video source captured into the ingest inbox.
---

# utility-youtube-read

Run, never reimplement:

```bash
python3 "$(dirname "$0")/script.py" --url=<youtube url> [--profile=<p>] [--lang=<code>] [--model=<m>] [--no-whisper] [--max=<n>] [--force]
```

Vault root: `$GILBERTO_ROOT`. Surface stdout JSON as-is; prose on stderr. ADR-0003 utility contract (`_lib/connector`); routed by `gilberto-capability-fetch` for `type`/`provider: youtube` when this plugin is registered in `anatomy/plugins.md` and installed (`$GILBERTO_UTILITY_PATH` also works).

- Channel mode: `--url` = `/@handle`, `/channel/<id>`, `/c/<n>`, `/user/<n>` (optional `/videos`, host allowlist as below) → `yt-dlp --flat-playlist` lists `…/videos` (newest first, 50 max); videos not in `_state.json` are read one by one through the single-video path (captions, Whisper fallback), at most `--max` (default 3, ≥1) per run; stdout `{"items":[{"id","path"}]}`. No new video starts after 90s (`BUDGET`; fetch kills at 120s) — the rest lands on the next run. One video failing → skipped, `skipped <id>: <code>` on stderr, others continue; exit 1 (first error) only when every attempted video failed. Unknown channel → `not-found`; no uploads → `{"items":[]}`; `--force` re-reads seen ids. Playlist and other paths → `provider` `no video id in url`.

- Requires `yt-dlp` pinned in `plugins/connector-media/requirements.txt` (`pip install -r`), found next to the Python interpreter or on `PATH`; run as subprocess; captions path is `--skip-download --write-subs --write-auto-subs --sub-format vtt` (no media download). Its payload never leaves the utility.
- Needs core `_lib`: `$GILBERTO_CORE_SKILLS` (set by `gilberto-capability-fetch`), else the sibling `plugins/gilberto-core/skills`; absent → `provider`.
- URL: `_lib/url_validate`, then host allowlist (`youtube.com` + subdomains, `youtu.be`), before any call. Forms: `watch?v=`, `youtu.be/`, `shorts/`, `embed/`, `live/` → canonical `https://www.youtube.com/watch?v=<id>` (the `source`).
- Captions: language = `--lang`, else video default, else `en`; manual captions preferred over auto for that language. No captions (or empty) → Whisper fallback: audio-only (`-f bestaudio`) into a temp dir, transcribed locally by `faster-whisper` (CPU int8, no cloud, no secrets) via shared `skills/_media/whisper.py`, temp dir deleted. `--no-whisper` → `not-found` (`reason: no-captions`). `--model` = `tiny|base|small|medium|large-v3` (default `base`; unknown → `provider` `bad-model`); Whisper language = `--lang`, else auto-detect. A whisper-read video is not re-transcribed unless `--force`.
- Long media: `gilberto-capability-fetch` kills utilities at 120s, so a long fallback via fetch fails `provider`; direct invocation is unbounded (audio download alone allows 90s per attempt).
- Output `_ingest/<slug>.md` (slug = ASCII-folded title, else video id; collision with a different source → `-2`, `-3`, …): frontmatter `type` (`intelligence-source`), `source`, `created`, `source_profile` (`youtube:<p>`, `<p>` default `default`; `youtube:<p>` also accepted), `title`, `transcript` (`captions:manual|captions:auto|whisper:<model>`); body `# title` + transcript.
- stdout success: `{"items":[{"id":"<video id>","path":"_ingest/<slug>.md"}]}`; already read → `{"items":[]}`, no write.
- State: `_ingest/.youtube-read/_state.json` (`{source: {fetched: [ids]}}`); missing/corrupt → empty. `--force` rewrites the file (`created` kept) and re-emits.
- Errors (exit 1, nothing written, stdout `{"errors":[{"code", ...}]}`): `auth` (age-gated/sign-in), `rate-limit` (HTTP 429), `not-found` (private/removed/no captions with `--no-whisper`), `provider` (invalid or non-YouTube URL, `yt-dlp` missing/failing, Whisper `reason`: `bad-model|whisper-missing|model-unavailable|transcribe-failed|empty-transcript|no-audio`, `_ingest/` missing, bad args). Rate-limit and transient failures retry with backoff (3 attempts).
- Writes only inside `$GILBERTO_ROOT/_ingest/` (file + state), atomically; no secrets.
- Upgrade pins (`yt-dlp`, `faster-whisper`): bump the exact versions in `plugins/connector-media/requirements.txt` → `pip install -r plugins/connector-media/requirements.txt` → run the skill tests (`pnpm --filter @gilberto/skill-tests test`) → smoke one caption-less video. First Whisper run downloads the model to the default Hugging Face cache (outside the vault); offline before cache → `model-unavailable`.
