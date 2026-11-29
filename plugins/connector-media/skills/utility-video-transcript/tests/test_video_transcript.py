import hashlib
import json

import pytest

from _lib import frontmatter
from _lib.connector import ConnectorError


def md_files(root):
    return sorted((root / "_ingest").glob("*.md"))


def state(root):
    return json.loads((root / "_ingest/.video-transcript/_state.json").read_text())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def err(out):
    return out["errors"][0]


# AC4
def test_writes_note_with_frontmatter_and_contract(run, root, media, tr):
    code, out, _ = run(f"--file={media}")
    assert code == 0 and out == {"items": [{"id": sha(media), "path": "_ingest/my-holiday-clip.md"}]}
    fm, body = frontmatter.parse(md_files(root)[0].read_text())
    assert fm["type"] == "intelligence-source" and fm["source"] == str(media.resolve())
    assert fm["source_profile"] == "local:default" and fm["title"] == "My Holiday Clip"
    assert fm["transcript"] == "whisper:base" and fm["created"]
    assert "local words here" in body
    assert tr.calls == [(str(media.resolve()), "base", None)]


def test_profile_model_lang(run, root, media, tr):
    code, _, _ = run(f"--file={media}", "--profile=work", "--model=small", "--lang=it")
    assert code == 0 and tr.calls[0][1:] == ("small", "it")
    fm = frontmatter.parse(md_files(root)[0].read_text())[0]
    assert fm["source_profile"] == "local:work" and fm["transcript"] == "whisper:small"


@pytest.mark.parametrize("ext", ["mp4", "mov", "mkv", "webm", "m4a", "mp3", "wav", "MP4"])
def test_allowed_extensions(run, root, tmp_path, tr, ext):
    f = tmp_path / f"a.{ext}"
    f.write_bytes(b"x")
    assert run(f"--file={f}")[0] == 0


# AC5
def test_rerun_is_noop_force_rewrites_keeping_created(run, root, media, tr):
    run(f"--file={media}")
    p = md_files(root)[0]
    p.write_text(p.read_text().replace(frontmatter.parse(p.read_text())[0]["created"], "1999-01-01"))
    tr.calls.clear()
    before = p.read_text()
    code, out, _ = run(f"--file={media}")
    assert code == 0 and out == {"items": []} and tr.calls == [] and p.read_text() == before
    tr.text = "new words"
    code, out, _ = run(f"--file={media}", "--force")
    assert code == 0 and out["items"][0]["path"] == "_ingest/my-holiday-clip.md"
    fm, body = frontmatter.parse(p.read_text())
    assert fm["created"] == "1999-01-01" and "new words" in body and len(md_files(root)) == 1


def test_state_keyed_by_hash_survives_rename(run, root, media, tr):
    run(f"--file={media}")
    assert sha(media) in state(root)["local"]["fetched"]
    moved = media.with_name("renamed.mp4")
    media.rename(moved)
    code, out, _ = run(f"--file={moved}")
    assert out == {"items": []} and len(tr.calls) == 1


def test_corrupt_state_treated_as_empty(run, root, media, tr):
    (root / "_ingest/.video-transcript").mkdir()
    (root / "_ingest/.video-transcript/_state.json").write_text("{not json")
    code, out, _ = run(f"--file={media}")
    assert code == 0 and len(out["items"]) == 1 and sha(media) in state(root)["local"]["fetched"]


def test_slug_collision_numeric_suffix(run, root, tmp_path, tr):
    a = tmp_path / "a" / "clip.mp4"
    b = tmp_path / "b" / "clip.mp4"
    for f, data in ((a, b"1"), (b, b"2")):
        f.parent.mkdir()
        f.write_bytes(data)
    run(f"--file={a}")
    code, out, _ = run(f"--file={b}")
    assert code == 0 and out["items"][0]["path"] == "_ingest/clip-2.md"
    assert [p.name for p in md_files(root)] == ["clip-2.md", "clip.md"]


# AC6
def test_missing_file_not_found(run, root, tmp_path, tr):
    code, out, _ = run(f"--file={tmp_path / 'nope.mp4'}")
    assert code == 1 and err(out)["code"] == "not-found" and tr.calls == [] and md_files(root) == []


def test_directory_not_found(run, root, tmp_path, tr):
    d = tmp_path / "dir.mp4"
    d.mkdir()
    code, out, _ = run(f"--file={d}")
    assert code == 1 and err(out)["code"] == "not-found"


def test_unreadable_not_found(run, root, media, tr, monkeypatch):
    import builtins

    real = builtins.open

    def op(p, *a, **k):
        if str(p) == str(media.resolve()):
            raise PermissionError("denied")
        return real(p, *a, **k)

    monkeypatch.setattr(builtins, "open", op)
    code, out, _ = run(f"--file={media}")
    assert code == 1 and err(out)["code"] == "not-found" and tr.calls == []


def test_bad_extension_provider(run, root, tmp_path, tr):
    f = tmp_path / "notes.txt"
    f.write_text("x")
    code, out, _ = run(f"--file={f}")
    assert code == 1 and err(out) == {"code": "provider", "reason": "unsupported-extension"} and tr.calls == []


def test_url_rejected_not_found(run, root, tr):
    code, out, _ = run("--file=https://example.com/a.mp4")
    assert code == 1 and err(out)["code"] == "not-found" and tr.calls == []


@pytest.mark.parametrize("reason", ["empty-transcript", "model-unavailable", "whisper-missing", "transcribe-failed", "bad-model"])
def test_transcriber_errors_nothing_written(run, root, media, tr, reason):
    tr.exc = ConnectorError("provider", reason=reason)
    code, out, _ = run(f"--file={media}")
    assert code == 1 and err(out) == {"code": "provider", "reason": reason}
    assert md_files(root) == [] and not (root / "_ingest/.video-transcript").exists()


def test_bad_model_before_hashing_or_transcribing(run, root, media, tr):
    code, out, _ = run(f"--file={media}", "--model=huge")
    assert code == 1 and err(out) == {"code": "provider", "reason": "bad-model"} and tr.calls == []


def test_ingest_missing_provider(run, root, media, tr):
    (root / "_ingest").rmdir()
    code, out, _ = run(f"--file={media}")
    assert code == 1 and err(out)["code"] == "provider" and tr.calls == []


def test_missing_file_arg(run, root):
    code, out, _ = run()
    assert code == 1 and err(out)["code"] == "provider"


def test_hash_streamed_in_chunks(mod, tmp_path):
    f = tmp_path / "big.mp4"
    f.write_bytes(b"a" * (3 * 1024 * 1024 + 5))
    assert mod._sha256(str(f)) == hashlib.sha256(f.read_bytes()).hexdigest()


def test_changed_content_same_path_rewrites_same_note(run, root, media, tr):
    run(f"--file={media}")
    media.write_bytes(b"different")
    tr.text = "second take"
    code, out, _ = run(f"--file={media}")
    assert code == 0 and len(out["items"]) == 1 and len(md_files(root)) == 1
    assert "second take" in md_files(root)[0].read_text()
