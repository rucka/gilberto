import json
import os
import subprocess
import sys

import pytest

from _lib import frontmatter
from yt_helpers import SCRIPT, SOURCE, URL, Ytdlp, fixture, info

ROOT = SCRIPT.parents[4]


def md_files(root):
    return sorted((root / "_ingest").glob("*.md"))


def state(root):
    return json.loads((root / "_ingest/.youtube-read/_state.json").read_text())


# AC1 — plugin manifest + marketplace entry
def test_manifest_and_marketplace_entry():
    plugin = json.loads((ROOT / "plugins/connector-media/.claude-plugin/plugin.json").read_text())
    assert plugin["name"] == "connector-media" and plugin["gilberto"]["kind"] == "connector"
    assert "version" not in plugin
    assert plugin["skills"] == ["./skills/utility-youtube-read", "./skills/utility-video-transcript"]
    assert "_media" not in "".join(plugin["skills"]) and "Whisper" in plugin["description"]
    for sk in plugin["skills"]:
        assert (ROOT / "plugins/connector-media" / sk / "script.py").is_file() and (ROOT / "plugins/connector-media" / sk / "SKILL.md").is_file()
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    entry = [e for e in market["plugins"] if e["name"] == "connector-media"]
    assert len(entry) == 1 and entry[0]["source"] == "./plugins/connector-media"


def test_requirements_exact_pin():
    lines = (ROOT / "plugins/connector-media/requirements.txt").read_text().split()
    assert any(l.startswith("yt-dlp==") and l.count("==") == 1 and l[8:].replace(".", "").isdigit() for l in lines)
    assert any(l.startswith("faster-whisper==") and l.count("==") == 1 and l[16:].replace(".", "").isdigit() for l in lines)


def test_skill_docs_document_fallback_and_upgrade():
    for sk in ("utility-youtube-read", "utility-video-transcript"):
        t = (ROOT / "plugins/connector-media/skills" / sk / "SKILL.md").read_text()
        assert "faster-whisper" in t and "requirements.txt" in t and "pip install -r" in t and "Upgrade" in t
    t = (ROOT / "plugins/connector-media/skills/utility-youtube-read/SKILL.md").read_text()
    assert "--no-whisper" in t and "--model" in t and "transcript" in t and "120s" in t and "no Whisper fallback" not in t


# clean_vtt (T-2)
def test_clean_vtt_auto_captions_no_duplicates_or_timestamps(mod):
    assert mod.clean_vtt(fixture("auto.vtt")) == "hello and welcome\nto the show\nbye"


def test_clean_vtt_manual_header_note_ids_tags_entities(mod):
    out = mod.clean_vtt(fixture("manual.vtt"))
    assert out == "Hello & welcome\nto the show"
    for bad in ("WEBVTT", "-->", "NOTE", "<c", "Kind:"):
        assert bad not in out


# AC2 + AC3
def test_writes_transcript_with_frontmatter_and_stdout_contract(run, root, ytdlp):
    ytdlp()
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and out == {"items": [{"id": "abc123XYZ_-", "path": "_ingest/my-talk-slow-mornings.md"}]}
    (p,) = md_files(root)
    fm, body = frontmatter.parse(p.read_text())
    assert set(fm) >= {"type", "source", "created", "source_profile", "title"}
    assert fm["source"] == SOURCE and fm["source_profile"] == "youtube:default"
    assert fm["title"] == "My Talk: Slow Mornings!" and fm["type"] == "intelligence-source"
    assert "hello and welcome\nto the show\nbye" in body and "-->" not in body


def test_profile_given_and_full_form(run, root, ytdlp):
    ytdlp()
    assert run(f"--url={URL}", "--profile=work")[0] == 0
    assert frontmatter.parse(md_files(root)[0].read_text())[0]["source_profile"] == "youtube:work"
    assert run(f"--url={URL}", "--profile=youtube:home", "--force")[0] == 0
    assert frontmatter.parse(md_files(root)[0].read_text())[0]["source_profile"] == "youtube:home"


@pytest.mark.parametrize("url", ["https://youtu.be/abc123XYZ_-", "https://m.youtube.com/watch?v=abc123XYZ_-&t=3s", "https://www.youtube.com/shorts/abc123XYZ_-"])
def test_url_forms_resolve_to_canonical_source(run, root, ytdlp, url):
    r = ytdlp()
    assert run(f"--url={url}")[0] == 0
    assert r.calls[0][-1] == SOURCE
    assert frontmatter.parse(md_files(root)[0].read_text())[0]["source"] == SOURCE


def test_captions_only_flags(run, ytdlp):
    r = ytdlp()
    run(f"--url={URL}")
    sub = r.calls[1]
    for f in ("--skip-download", "--write-subs", "--write-auto-subs"):
        assert f in sub
    assert all("--skip-download" in c for c in r.calls)


# AC4
def test_manual_preferred_over_auto(run, ytdlp):
    r = ytdlp(meta=info(subtitles={"en": [{"ext": "vtt"}]}, automatic_captions={"en": [{"ext": "vtt"}]}), vtt=fixture("manual.vtt"))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and "--write-subs" in r.calls[1]
    assert r.calls[1][r.calls[1].index("--sub-langs") + 1] == "en"


def test_manual_other_lang_loses_to_auto_in_requested_lang(run, ytdlp):
    r = ytdlp(meta=info(subtitles={"de": [{}]}, automatic_captions={"en": [{}]}))
    assert run(f"--url={URL}")[0] == 0
    assert r.calls[1][r.calls[1].index("--sub-langs") + 1] == "en"


@pytest.mark.parametrize("meta_lang,flag,want", [("it", None, "it"), (None, None, "en"), ("it", "fr", "fr")])
def test_language_precedence(run, ytdlp, meta_lang, flag, want):
    r = ytdlp(meta=info(language=meta_lang, subtitles={want: [{}]}, automatic_captions={}))
    code, out, _ = run(f"--url={URL}", *([f"--lang={flag}"] if flag else []))
    assert code == 0, out
    assert r.calls[1][r.calls[1].index("--sub-langs") + 1] == want


# AC5
def test_reread_skips_write_and_emission(run, root, ytdlp):
    ytdlp()
    run(f"--url={URL}")
    (p,) = md_files(root)
    before = p.read_text()
    p.write_text(before + "edited\n")
    code, out, err = run(f"--url={URL}")
    assert code == 0 and out == {"items": []} and p.read_text() == before + "edited\n"
    assert state(root)[SOURCE]["fetched"] == ["abc123XYZ_-"]


def test_force_rewrites_same_file_keeps_created(run, root, ytdlp):
    ytdlp()
    run(f"--url={URL}")
    (p,) = md_files(root)
    p.write_text(frontmatter.set_key(p.read_text(), "created", "1999-01-01").replace("hello and welcome", "STALE"))
    code, out, _ = run(f"--url={URL}", "--force")
    assert code == 0 and len(out["items"]) == 1 and md_files(root) == [p]
    fm, body = frontmatter.parse(p.read_text())
    assert "STALE" not in body and fm["created"] == "1999-01-01"
    assert state(root)[SOURCE]["fetched"] == ["abc123XYZ_-"]


def test_corrupt_state_treated_as_empty(run, root, ytdlp):
    ytdlp()
    d = root / "_ingest/.youtube-read"
    d.mkdir()
    (d / "_state.json").write_text("{not json")
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and len(out["items"]) == 1
    assert state(root)[SOURCE]["fetched"] == ["abc123XYZ_-"]


def test_slug_collision_numeric_suffix(run, root, ytdlp):
    ytdlp()
    (root / "_ingest/my-talk-slow-mornings.md").write_text("---\nsource: \"https://other\"\n---\nx\n")
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and out["items"][0]["path"] == "_ingest/my-talk-slow-mornings-2.md"
    assert (root / "_ingest/my-talk-slow-mornings.md").read_text().endswith("x\n")


def test_untitled_video_slug_from_id(run, root, ytdlp):
    ytdlp(meta=info(title=""))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and out["items"][0]["path"] == "_ingest/abc123xyz.md"


# AC6 — errors
def err(out):
    return out["errors"][0]["code"]


@pytest.mark.parametrize(
    "stderr,code",
    [
        ("ERROR: [youtube] x: HTTP Error 429: Too Many Requests", "rate-limit"),
        ("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "not-found"),
        ("ERROR: [youtube] x: Video unavailable. This video has been removed by the uploader", "not-found"),
        ("ERROR: [youtube] x: Sign in to confirm your age. This video may be inappropriate", "auth"),
        ("ERROR: something weird happened with message and page", "provider"),
    ],
)
def test_error_mapping(run, root, ytdlp, stderr, code):
    ytdlp(fail=[(1, stderr)] * 5)
    c, out, _ = run(f"--url={URL}")
    assert c == 1 and err(out) == code and set(out) == {"errors"}
    assert md_files(root) == [] and not (root / "_ingest/.youtube-read").exists()


def test_no_captions_not_found_reason(run, root, ytdlp):
    ytdlp(meta=info(subtitles={}, automatic_captions={}))
    c, out, _ = run(f"--url={URL}", "--no-whisper")
    assert c == 1 and err(out) == "not-found" and out["errors"][0]["reason"] == "no-captions"
    assert md_files(root) == []


def test_empty_caption_file_not_found(run, root, ytdlp):
    ytdlp(vtt="WEBVTT\n\n")
    c, out, _ = run(f"--url={URL}", "--no-whisper")
    assert c == 1 and err(out) == "not-found" and md_files(root) == []


def test_rate_limit_retried_with_backoff_then_ok(run, root, ytdlp, mod):
    sleeps = []
    mod._sleep = sleeps.append
    r = ytdlp(fail=[(1, "HTTP Error 429"), (1, "HTTP Error 429")])
    c, out, _ = run(f"--url={URL}")
    assert c == 0 and len(out["items"]) == 1 and sleeps == [0.5, 1.0]
    assert len(r.calls) == 4


def test_rate_limit_exhausted(run, ytdlp, mod):
    r = ytdlp(fail=[(1, "HTTP Error 429")] * 5)
    c, out, _ = run(f"--url={URL}")
    assert c == 1 and err(out) == "rate-limit" and len(r.calls) == 3


def test_transient_failure_retried_then_provider(run, ytdlp, mod):
    r = ytdlp(fail=[OSError("boom")] * 5)
    c, out, _ = run(f"--url={URL}")
    assert c == 1 and err(out) == "provider" and len(r.calls) == 3


def test_not_found_not_retried(run, ytdlp):
    r = ytdlp(fail=[(1, "Private video")] * 5)
    run(f"--url={URL}")
    assert len(r.calls) == 1


def test_ytdlp_missing_is_provider(root, mod, monkeypatch):
    monkeypatch.setattr(mod, "_binary", lambda: None)
    real = type(mod)("x")
    import importlib.util

    spec = importlib.util.spec_from_file_location("fresh_yt", SCRIPT)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    monkeypatch.setattr(real, "_binary", lambda: None)
    with pytest.raises(real.ConnectorError) as e:
        real._runner(["x"], str(root), 1)
    assert e.value.code == "provider"


def test_ytdlp_missing_end_to_end(root, tmp_path):
    p = subprocess.run([sys.executable, str(SCRIPT), f"--url={URL}"], env={"GILBERTO_ROOT": str(root), "PATH": str(tmp_path / "empty")}, capture_output=True, text=True, timeout=60)
    out = json.loads(p.stdout)
    assert p.returncode == 1 and err(out) == "provider"


def test_ingest_missing_is_provider(run, tmp_path, ytdlp):
    (tmp_path / "bare").mkdir()
    r = ytdlp()
    c, out, _ = run(f"--url={URL}", env_root=tmp_path / "bare")
    assert c == 1 and err(out) == "provider" and r.calls == []


# validation — before any call, nothing written
@pytest.mark.parametrize("url", ["https://example.com/watch?v=abc123XYZ_-", "https://youtube.com.evil.com/watch?v=abc123XYZ_-", "https://notyoutube.com/watch?v=abc123XYZ_-", "ftp://youtube.com/x", "not a url", "https://www.youtube.com/watch", "https://www.youtube.com/@channel"])
def test_invalid_or_foreign_url_provider_no_call(run, root, ytdlp, url):
    r = ytdlp()
    c, out, _ = run(f"--url={url}")
    assert c == 1 and err(out) == "provider" and out["errors"][0].get("reason")
    assert r.calls == [] and md_files(root) == []


def test_missing_url_arg_json_error(run):
    c, out, _ = run()
    assert c == 1 and err(out) == "provider"


# AC7 — capability-fetch routes provider: youtube to this utility via $GILBERTO_UTILITY_PATH
def test_capability_fetch_routes_youtube_provider(tmp_path):
    core = ROOT / "plugins/gilberto-core/skills"
    sys.path.insert(0, str(core))
    import importlib.util

    spec = importlib.util.spec_from_file_location("capability_fetch", core / "gilberto-capability-fetch/script.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    fetch.SKILLS = str(tmp_path / "no-core-utilities")
    vault = tmp_path / "vault"
    (vault / "_ingest").mkdir(parents=True)
    # fake yt-dlp on PATH: metadata json, then a vtt file
    bindir = tmp_path / "bin"
    bindir.mkdir()
    exe = bindir / "yt-dlp"
    exe.write_text(
        "#!%s\nimport json, sys\nif '--dump-single-json' in sys.argv:\n    print(json.dumps(%r))\nelse:\n    open('abc123XYZ_-.en.vtt', 'w').write(%r)\n" % (sys.executable, info(), fixture("manual.vtt"))
    )
    exe.chmod(0o755)
    entry = {"pillar": "intelligence", "contributor": "core", "url": URL, "provider": "youtube", "profile": "default"}
    env = {"GILBERTO_UTILITY_PATH": str(SCRIPT.parents[1]), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    kind, items = fetch.dispatch(str(vault), entry, env)
    assert kind == "items" and items == [{"id": "abc123XYZ_-", "path": "_ingest/my-talk-slow-mornings.md"}]
    assert frontmatter.parse((vault / items[0]["path"]).read_text())[0]["source_profile"] == "youtube:default"


def test_core_lib_resolved_from_env_when_not_sibling(tmp_path, root):
    lone = tmp_path / "lone"
    lone.mkdir()
    (lone / "script.py").write_text(SCRIPT.read_text())
    base = {"GILBERTO_ROOT": str(root), "PATH": str(tmp_path / "empty")}
    p = subprocess.run([sys.executable, str(lone / "script.py"), f"--url={URL}"], env=base, capture_output=True, text=True, timeout=60)
    assert p.returncode == 1 and json.loads(p.stdout)["errors"][0]["code"] == "provider" and "core _lib" in p.stdout
    core = ROOT / "plugins/gilberto-core/skills"
    p = subprocess.run([sys.executable, str(lone / "script.py"), f"--url={URL}"], env={**base, "GILBERTO_CORE_SKILLS": str(core)}, capture_output=True, text=True, timeout=60)
    assert "core _lib" not in p.stdout and json.loads(p.stdout)["errors"][0]["reason"] == "yt-dlp not installed"
