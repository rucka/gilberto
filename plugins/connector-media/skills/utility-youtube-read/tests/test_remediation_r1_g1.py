import importlib.util
import os
import shutil
import sys

from _lib import frontmatter
from yt_helpers import SCRIPT, URL, fixture, info

CORE = SCRIPT.parents[3] / "gilberto-core" / "skills"


# r0-1 / AC4 — a manual caption in a regional variant beats the automatic one in the exact requested language
def test_manual_regional_variant_beats_auto_exact_language(run, ytdlp):
    r = ytdlp(meta=info(subtitles={"en-US": [{"ext": "vtt"}]}, automatic_captions={"en": [{"ext": "vtt"}]}), vtt=fixture("manual.vtt"))
    code, out, _ = run(f"--url={URL}")
    assert code == 0, out
    assert r.calls[1][r.calls[1].index("--sub-langs") + 1] == "en-US"


# r0-2 / AC7 — capability-fetch hands its core skills dir to the utility: with NO sibling gilberto-core, `_lib` resolves only via that env
def test_fetch_env_alone_lets_isolated_utility_resolve_core_lib(tmp_path, monkeypatch):
    monkeypatch.delenv("GILBERTO_CORE_SKILLS", raising=False)
    spec = importlib.util.spec_from_file_location("capability_fetch_r1g1", CORE / "gilberto-capability-fetch" / "script.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    assert fetch.SKILLS == str(CORE)
    util = tmp_path / "x" / "y" / "z" / "utilities" / "utility-youtube-read"
    util.mkdir(parents=True)
    shutil.copy(SCRIPT, util / "script.py")
    assert not os.path.isdir(util / ".." / ".." / ".." / ".." / "gilberto-core")
    vault = tmp_path / "vault"
    (vault / "_ingest").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    exe = bindir / "yt-dlp"
    exe.write_text("#!%s\nimport json, sys\nif '--dump-single-json' in sys.argv:\n    print(json.dumps(%r))\nelse:\n    open('abc123XYZ_-.en.vtt', 'w').write(%r)\n" % (sys.executable, info(), fixture("manual.vtt")))
    exe.chmod(0o755)
    entry = {"pillar": "intelligence", "contributor": "core", "url": URL, "provider": "youtube", "profile": "default"}
    env = {"GILBERTO_UTILITY_PATH": str(util.parent), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    kind, items = fetch.dispatch(str(vault), entry, env)
    assert kind == "items" and [i["id"] for i in items] == ["abc123XYZ_-"]
    assert frontmatter.parse((vault / items[0]["path"]).read_text())[0]["source_profile"] == "youtube:default"
