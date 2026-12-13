import json
import os
import subprocess
import sys

import pytest

from _lib import frontmatter
from fetch_helpers import SCRIPT, block

PLUGINS = SCRIPT.parents[3]
FORGE = SCRIPT.parents[1] / "mechanic-forge-source" / "script.py"
UTIL = """import json, sys
print(json.dumps({{"items": [{{"id": {tag!r}, "markdown": "---\\ntype: article\\n---\\n\\n{tag}\\n"}}]}}))
"""


def plugin(base, name, tag="x", util="utility-foo-read"):
    d = base / name / "skills" / util
    d.mkdir(parents=True, exist_ok=True)
    (d / "script.py").write_text(UTIL.format(tag=tag))
    return base / name


def registry(root, *names):
    rows = "".join(f"| {n} | 1.0.0 | 2026-11-29 |\n" for n in names)
    f = root / "anatomy/plugins.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("# Plugins\n\n| Plugin | Version | Installed |\n| --- | --- | --- |\n" + rows)


def installed(home, **paths):
    f = home / ".claude/plugins/installed_plugins.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"version": 2, "plugins": {f"{n}@mk": [{"scope": "user", "installPath": str(p)}] for n, p in paths.items()}}))


@pytest.fixture
def ctx(fetch, source, tmp_path):
    fetch.mod.SKILLS = str(tmp_path / "repo/plugins/gilberto-core/skills")
    source("intelligence", "core", block("https://a.example/f", type="foo"))
    home = tmp_path / "home"
    home.mkdir()

    def go(**env):
        code, out, _ = fetch(env={"HOME": str(home), **env})
        return out

    go.home, go.repo, go.root = home, tmp_path / "repo/plugins", fetch.root
    return go


def body(ctx, out):
    return (ctx.root / out["written"][0]).read_text()


def test_registered_installed_plugin_searched(ctx, tmp_path):
    registry(ctx.root, "p")
    installed(ctx.home, p=plugin(tmp_path / "cache", "p", "from-install"))
    assert "from-install" in body(ctx, ctx())


def test_order_env_then_plugin_then_core(ctx, tmp_path, utility):
    registry(ctx.root, "p")
    installed(ctx.home, p=plugin(tmp_path / "cache", "p", "plugin"))
    core = tmp_path / "repo/plugins/gilberto-core/skills/utility-foo-read"
    core.mkdir(parents=True)
    (core / "script.py").write_text(UTIL.format(tag="core"))
    assert "plugin" in body(ctx, ctx())
    utility("utility-foo-read", [{"id": "e", "markdown": "---\ntype: article\n---\n\nenv\n"}])
    assert "env" in body(ctx, ctx(GILBERTO_UTILITY_PATH=utility.path))


def test_plugin_before_core_when_no_env(ctx, tmp_path):
    registry(ctx.root, "p")
    installed(ctx.home, p=plugin(tmp_path / "cache", "p", "plugin"))
    core = tmp_path / "repo/plugins/gilberto-core/skills/utility-foo-read"
    core.mkdir(parents=True)
    (core / "script.py").write_text(UTIL.format(tag="core"))
    assert "plugin" in body(ctx, ctx())


def test_unregistered_not_searched(ctx, tmp_path):
    registry(ctx.root, "other")
    installed(ctx.home, p=plugin(tmp_path / "cache", "p"))
    plugin(ctx.repo, "p")
    out = ctx()
    assert out["status"] == "error" and out["errors"][0]["code"] == "UNKNOWN_TYPE"


def test_no_registry_file(ctx, tmp_path):
    installed(ctx.home, p=plugin(tmp_path / "cache", "p"))
    assert ctx()["errors"][0]["code"] == "UNKNOWN_TYPE"


@pytest.mark.parametrize("content", [None, "not json", "[]", '{"plugins": []}', '{"plugins": {"p@mk": "x"}}', '{"plugins": {"p@mk": [{"installPath": 5}, "y", {}]}}', '{"plugins": {"p@mk": [{"installPath": "/nonexistent/dir"}]}}', '{"plugins": {"p@mk": [{"installPath": "rel/path"}]}}'])
def test_installed_json_unusable_skipped_silently(ctx, content):
    registry(ctx.root, "p")
    if content is not None:
        f = ctx.home / ".claude/plugins/installed_plugins.json"
        f.parent.mkdir(parents=True)
        f.write_text(content)
    out = ctx()
    assert out["errors"][0]["code"] == "UNKNOWN_TYPE"


def test_no_home(ctx, tmp_path, fetch):
    registry(ctx.root, "p")
    code, out, _ = fetch(env={"HOME": ""})
    assert out["errors"][0]["code"] == "UNKNOWN_TYPE"


def test_repo_fallback_and_stale_install_path(ctx, tmp_path):
    registry(ctx.root, "p")
    plugin(ctx.repo, "p", "from-repo")
    assert "from-repo" in body(ctx, ctx())
    (ctx.root / "anatomy/playbooks/intelligence/sources/core/_state.json").unlink()
    installed(ctx.home, p=tmp_path / "gone")
    assert "from-repo" in body(ctx, ctx())


def test_install_path_beats_repo(ctx, tmp_path):
    registry(ctx.root, "p")
    plugin(ctx.repo, "p", "from-repo")
    installed(ctx.home, p=plugin(tmp_path / "cache", "p", "from-install"))
    assert "from-install" in body(ctx, ctx())


def test_registered_name_must_be_slug(ctx, tmp_path):
    registry(ctx.root, "../escape")
    plugin(tmp_path / "repo", "escape")
    assert ctx()["errors"][0]["code"] == "UNKNOWN_TYPE"


def test_script_symlink_escape_ignored(ctx, tmp_path):
    registry(ctx.root, "p")
    p = tmp_path / "cache/p/skills"
    p.mkdir(parents=True)
    outside = plugin(tmp_path, "outside", "evil", util="utility-foo-read") / "skills/utility-foo-read"
    (p / "utility-foo-read").symlink_to(outside)
    installed(ctx.home, p=tmp_path / "cache/p")
    assert ctx()["errors"][0]["code"] == "UNKNOWN_TYPE"


FAKE_YTDLP = """#!{py}
import json, os, sys
a = sys.argv[1:]
if "--flat-playlist" in a:
    print(json.dumps({{"entries": [{{"id": i}} for i in ("vid00000001", "vid00000002", "vid00000003", "vid00000004")]}}))
elif "--dump-single-json" in a:
    vid = a[-1].rsplit("=", 1)[-1]
    print(json.dumps({{"id": vid, "title": "Title " + vid, "language": "en", "subtitles": {{}}, "automatic_captions": {{"en": [{{"ext": "vtt"}}]}}}}))
else:
    vid = a[-1].rsplit("=", 1)[-1]
    open(os.path.join(os.getcwd(), vid + ".en.vtt"), "w").write("WEBVTT\\n\\n00:00:00.000 --> 00:00:01.000\\nwords of " + vid + "\\n")
"""


def test_e2e_channel_source_to_ingest(tmp_path):
    root, home, bin_ = tmp_path / "vault", tmp_path / "home", tmp_path / "bin"
    for d in (root / "anatomy", root / "intelligence", root / "_ingest", bin_):
        d.mkdir(parents=True)
    exe = bin_ / "yt-dlp"
    exe.write_text(FAKE_YTDLP.format(py=sys.executable))
    exe.chmod(0o755)
    registry(root, "connector-media")
    installed(home, **{"connector-media": PLUGINS / "connector-media"})
    env = {**os.environ, "GILBERTO_ROOT": str(root), "HOME": str(home), "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    env.pop("GILBERTO_UTILITY_PATH", None)
    f = subprocess.run([sys.executable, str(FORGE), "--type=youtube", "--url=https://www.youtube.com/@some.handle/videos", "--cadence=daily", "--contributor=connector-media", "--target-pillar=intelligence", "--target-topic=ai-news"], env=env, capture_output=True, text=True, timeout=60)
    assert f.returncode == 0, f.stdout + f.stderr
    assert (root / "anatomy/playbooks/intelligence/sources/connector-media.md").is_file()
    run = lambda: subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120)
    p = run()
    out = json.loads(p.stdout)
    assert p.returncode == 0 and out["status"] == "ok" and len(out["written"]) == 3, p.stdout + p.stderr
    for rel in out["written"]:
        fm, text = frontmatter.parse((root / rel).read_text())
        assert fm["type"] == "intelligence-source" and fm["source"].startswith("https://www.youtube.com/watch?v=vid") and fm["created"] and fm["transcript"] == "captions:auto"
        assert "words of vid" in text
    again = json.loads(run().stdout)
    assert len(again["written"]) == 1  # only the 4th video is new
