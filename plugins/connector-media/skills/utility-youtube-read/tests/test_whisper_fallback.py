import os

import pytest

from _lib import frontmatter
from _lib.connector import ConnectorError
from yt_helpers import SOURCE, URL, info

NOCAP = dict(subtitles={}, automatic_captions={})


def fm_of(root):
    (p,) = sorted((root / "_ingest").glob("*.md"))
    return frontmatter.parse(p.read_text())


def audio_calls(r):
    return [c for c in r.calls if "bestaudio" in c]


def err(out):
    return out["errors"][0]


# AC1 — captions unchanged, no media download, no Whisper
@pytest.mark.parametrize("meta,kind", [(info(), "auto"), (info(subtitles={"en": [{"ext": "vtt"}]}, automatic_captions={}), "manual")])
def test_captions_no_audio_no_whisper_and_transcript_key(run, root, ytdlp, tr, meta, kind):
    r = ytdlp(meta=meta)
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and len(out["items"]) == 1
    assert audio_calls(r) == [] and tr.calls == []
    assert fm_of(root)[0]["transcript"] == f"captions:{kind}"


# AC2 — no captions -> audio-only into temp dir -> Whisper -> same write path
def test_no_captions_falls_back_to_whisper(run, root, ytdlp, tr):
    r = ytdlp(meta=info(**NOCAP))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and out == {"items": [{"id": "abc123XYZ_-", "path": "_ingest/my-talk-slow-mornings.md"}]}
    (a,) = audio_calls(r)
    assert a[a.index("-f") + 1] == "bestaudio" and "--no-playlist" in a and "--skip-download" not in a
    assert a[a.index("-o") + 1] == "%(id)s.%(ext)s" and a[-1] == SOURCE
    assert tr.calls == [("abc123XYZ_-.m4a", "base", None)]
    fm, body = fm_of(root)
    assert fm["transcript"] == "whisper:base" and fm["source"] == SOURCE and fm["source_profile"] == "youtube:default"
    assert fm["title"] == "My Talk: Slow Mornings!" and "whisper words here" in body


def test_empty_caption_file_also_falls_back(run, root, ytdlp, tr):
    ytdlp(vtt="WEBVTT\n\n")
    code, _, _ = run(f"--url={URL}")
    assert code == 0 and tr.calls and fm_of(root)[0]["transcript"] == "whisper:base"


def test_model_and_lang_passed_to_transcriber(run, root, ytdlp, tr):
    ytdlp(meta=info(**NOCAP))
    code, _, _ = run(f"--url={URL}", "--model=small", "--lang=it")
    assert code == 0 and tr.calls == [("abc123XYZ_-.m4a", "small", "it")]
    assert fm_of(root)[0]["transcript"] == "whisper:small"


def test_bad_model_fails_before_audio_download(run, root, ytdlp, tr):
    r = ytdlp(meta=info(**NOCAP))
    code, out, _ = run(f"--url={URL}", "--model=huge")
    assert code == 1 and err(out)["code"] == "provider" and err(out)["reason"] == "bad-model"
    assert audio_calls(r) == [] and tr.calls == []


def test_media_only_in_temp_dir_removed_after(run, root, ytdlp, tr):
    ytdlp(meta=info(**NOCAP))
    run(f"--url={URL}")
    (path,) = tr.files
    assert not os.path.exists(path) and not os.path.exists(os.path.dirname(path))
    assert [p.name for p in (root / "_ingest").iterdir() if not p.name.startswith(".")] == ["my-talk-slow-mornings.md"]


# AC3
def test_no_whisper_keeps_not_found(run, root, ytdlp, tr):
    r = ytdlp(meta=info(**NOCAP))
    code, out, _ = run(f"--url={URL}", "--no-whisper")
    assert code == 1 and err(out)["code"] == "not-found" and err(out)["reason"] == "no-captions"
    assert audio_calls(r) == [] and tr.calls == [] and list((root / "_ingest").glob("*.md")) == []


# fallback errors
@pytest.mark.parametrize(
    "stderr,code",
    [
        ("ERROR: HTTP Error 429: Too Many Requests", "rate-limit"),
        ("ERROR: Private video. Sign in if you've been granted access", "not-found"),
        ("ERROR: Sign in to confirm your age", "auth"),
        ("ERROR: something weird happened with message", "provider"),
    ],
)
def test_audio_fetch_errors_mapped(run, root, ytdlp, tr, stderr, code):
    ytdlp(meta=info(**NOCAP), fail=[None] + [(1, stderr)] * 5)
    c, out, _ = run(f"--url={URL}")
    assert c == 1 and err(out)["code"] == code and tr.calls == []
    assert list((root / "_ingest").glob("*.md")) == [] and not (root / "_ingest/.youtube-read").exists()


def test_audio_transient_retried(run, root, ytdlp, tr):
    r = ytdlp(meta=info(**NOCAP), fail=[None, (1, "HTTP Error 429")])
    code, _, _ = run(f"--url={URL}")
    assert code == 0 and len(audio_calls(r)) == 2


def test_no_audio_file_is_provider_no_audio(run, root, ytdlp, tr):
    ytdlp(meta=info(**NOCAP), audio=None)
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and err(out)["code"] == "provider" and err(out)["reason"] == "no-audio" and tr.calls == []


@pytest.mark.parametrize("reason", ["empty-transcript", "model-unavailable", "whisper-missing", "transcribe-failed"])
def test_transcriber_errors_propagate_nothing_written(run, root, ytdlp, tr, reason):
    ytdlp(meta=info(**NOCAP))
    tr.exc = ConnectorError("provider", reason=reason)
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and err(out) == {"code": "provider", "reason": reason}
    assert list((root / "_ingest").glob("*.md")) == [] and not (root / "_ingest/.youtube-read").exists()


# idempotency by video id unchanged
def test_whisper_video_not_retranscribed_unless_force(run, root, ytdlp, tr):
    ytdlp(meta=info(**NOCAP))
    run(f"--url={URL}")
    tr.calls.clear()
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and out == {"items": []} and tr.calls == []
    code, out, _ = run(f"--url={URL}", "--force")
    assert code == 0 and len(out["items"]) == 1 and len(tr.calls) == 1


def test_real_transcribe_wires_media_whisper(monkeypatch):
    import importlib.util
    import sys

    from yt_helpers import SCRIPT

    spec = importlib.util.spec_from_file_location("yt_fresh", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    from _media import whisper

    assert m.MODELS == whisper.MODELS
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(ConnectorError) as e:
        m._transcribe("x.m4a", "base", None)
    assert e.value.extra["reason"] == "whisper-missing"
