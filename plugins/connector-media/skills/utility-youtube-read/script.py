import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from urllib.parse import parse_qs, urlsplit

_HERE = os.path.dirname(os.path.abspath(__file__))


def _core_skills():
    """Core skills dir (hosts `_lib`): `$GILBERTO_CORE_SKILLS`, else the sibling `gilberto-core` plugin."""
    for d in (os.environ.get("GILBERTO_CORE_SKILLS"), os.path.join(_HERE, "..", "..", "..", "gilberto-core", "skills")):
        if d and os.path.isfile(os.path.join(d, "_lib", "connector.py")):
            return d


_core = _core_skills()
if _core:
    sys.path.insert(0, _core)
try:
    from _lib import connector, frontmatter, result, vault_io  # noqa: E402
    from _lib.atomic_write import Transaction  # noqa: E402
    from _lib.connector import ConnectorError  # noqa: E402
    from _lib.result import MechanicError  # noqa: E402
    from _lib.url_validate import validate_url  # noqa: E402
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "core _lib not found (set GILBERTO_CORE_SKILLS)"}]}))
    sys.exit(1)

PROVIDER = "youtube"
TIMEOUT = 15  # 2 calls x 3 attempts x 15s + backoff < capability-fetch TIMEOUT (120)
OUT = "_ingest"
STATE = ".youtube-read/_state.json"
BUDGET = 90  # channel mode: no new video starts after this (capability-fetch kills at 120s)
LIST_LIMIT = 50
_clock = time.monotonic
AUDIO_TIMEOUT = 90  # audio-only download; capability-fetch still kills the whole utility at 120s
HOSTS = ("youtube.com", "youtu.be")
_sleep = time.sleep
MODELS = ("tiny", "base", "small", "medium", "large-v3")  # mirrors _media.whisper.MODELS


def _transcribe(path, model, lang):
    """Lazy: the caption path never needs `_media` nor faster-whisper (tests replace this)."""
    sys.path.insert(0, os.path.join(_HERE, ".."))
    from _media import whisper

    return whisper.transcribe(path, model=model, lang=lang)


def _binary():
    path = os.pathsep.join([os.path.dirname(sys.executable), os.environ.get("PATH", "")])
    return shutil.which("yt-dlp", path=path)


def _runner(argv, cwd, timeout):
    """-> (returncode, stdout, stderr); the one place that spawns yt-dlp (tests replace it)."""
    exe = _binary()
    if not exe:
        raise ConnectorError("provider", reason="yt-dlp not installed")
    try:
        p = subprocess.run([exe, "--ignore-config", *argv], cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise OSError("yt-dlp timed out")
    except FileNotFoundError:
        raise ConnectorError("provider", reason="yt-dlp not installed")
    return p.returncode, p.stdout, p.stderr


_TRANSIENT = re.compile(r"HTTP Error 5\d\d|timed out|temporary failure|connection (reset|refused|aborted)|unable to download (webpage|video data)", re.I)


def _classify(stderr):
    """yt-dlp stderr -> ConnectorError (or OSError when transient, so `connector.retry` backs off)."""
    s = stderr or ""
    reason = s.strip().splitlines()[-1][:200] if s.strip() else "yt-dlp failed"
    if re.search(r"HTTP Error 429|Too Many Requests", s, re.I):
        return ConnectorError("rate-limit", reason=reason)
    if re.search(r"HTTP Error 404|Private video|has been removed|Video unavailable|account.*terminated|does not exist|not available", s, re.I):
        return ConnectorError("not-found", reason=reason)
    if re.search(r"\bage[- ]?(restrict|gate|verif)|confirm your age|sign in|members-only|join this channel|login required", s, re.I):
        return ConnectorError("auth", reason=reason)
    if _TRANSIENT.search(s):
        return OSError(reason)
    return ConnectorError("provider", reason=reason)


def _ytdlp(argv, cwd, timeout=TIMEOUT):
    def once():
        code, out, err = _runner(argv, cwd, timeout)
        if code:
            e = _classify(err)
            raise e
        return out

    return connector.retry(once, sleep=lambda s: _sleep(s))


def _bad(reason, **extra):
    return ConnectorError("provider", reason=reason, **extra)


def _parts(raw):
    """Validate + host-allowlist before any call -> (split url, host, path parts)."""
    try:
        validate_url(raw)
    except MechanicError as e:
        raise _bad(e.extra.get("reason", "invalid url"))
    u = urlsplit(raw)
    host = u.hostname.lower()
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise _bad("host not allowed", host=host)
    return u, host, [p for p in u.path.split("/") if p]


_CHANNEL = re.compile(r"@[\w.%-]{1,100}|(?:channel|c|user)/[\w.%-]{1,100}")


def _channel_url(raw):
    """Channel URL (`/@h`, `/channel/<id>`, `/c/<n>`, `/user/<n>`, optional `/videos`) -> its `/videos` listing URL, else None."""
    u, host, parts = _parts(raw)
    if host == "youtu.be":
        return None
    if parts[-1:] == ["videos"]:
        parts = parts[:-1]
    path = "/".join(parts)
    return f"https://www.youtube.com/{path}/videos" if _CHANNEL.fullmatch(path) else None


def _video_url(raw):
    u, host, parts = _parts(raw)
    if host == "youtu.be":
        vid = parts[0] if parts else ""
    elif parts[:1] in (["shorts"], ["embed"], ["live"]):
        vid = parts[1] if len(parts) > 1 else ""
    else:
        vid = (parse_qs(u.query).get("v") or [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,32}", vid):
        raise _bad("no video id in url")
    return f"https://www.youtube.com/watch?v={vid}"


def _pick(info, lang):
    """-> (caption language key, kind) ; manual beats auto; no captions -> not-found."""
    lang = lang or info.get("language") or "en"
    for kind, table in (("manual", info.get("subtitles")), ("auto", info.get("automatic_captions"))):
        keys = [k for k, v in (table or {}).items() if v and k != "live_chat"]
        for k in [lang] + sorted(k for k in keys if k.startswith(lang + "-")):
            if k in keys:
                return k, kind
    raise ConnectorError("not-found", reason="no-captions", lang=lang)


_TAG = re.compile(r"<[^>]*>")


def clean_vtt(text):
    """WebVTT -> plain transcript: no header/NOTE/cue ids/timestamps/inline tags, consecutive duplicate lines dropped."""
    kept = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = block.split("\n")
        cue = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if cue is None:
            continue
        for line in lines[cue + 1 :]:
            line = " ".join(html.unescape(_TAG.sub("", line)).split())
            if line and (not kept or kept[-1] != line):
                kept.append(line)
    return "\n".join(kept)


def _slug(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:64].strip("-")


def _target(ingest, slug, source):
    """-> (path, exists): file already holding this source (slug or slug-N), else first free name."""
    n = 1
    while True:
        base = slug if n == 1 else f"{slug[: 64 - len(str(n)) - 1].strip('-')}-{n}"
        path = os.path.join(ingest, f"{base}.md")
        if not os.path.exists(path):
            return path, False
        with open(path, encoding="utf-8") as f:
            if frontmatter.parse(f.read())[0].get("source") == source:
                return path, True
        n += 1


def _audio(source, vid, tmp):
    """Audio-only download into `tmp` -> file path."""
    _ytdlp(["-f", "bestaudio", "--no-playlist", "--no-warnings", "-o", "%(id)s.%(ext)s", source], tmp, AUDIO_TIMEOUT)
    files = sorted(f for f in os.listdir(tmp) if f.startswith(vid) and not f.endswith((".vtt", ".part", ".json")))
    if not files:
        raise _bad("no-audio")
    return os.path.join(tmp, files[0])


def _captions(source, info, lang, tmp):
    """-> (text, 'captions:<kind>'); no usable captions -> not-found `no-captions`."""
    key, kind = _pick(info, lang)
    _ytdlp(["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", key, "--sub-format", "vtt", "--no-playlist", "--no-warnings", "-o", "%(id)s.%(ext)s", source], tmp)
    vtts = sorted(f for f in os.listdir(tmp) if f.endswith(".vtt"))
    text = clean_vtt(open(os.path.join(tmp, vtts[0]), encoding="utf-8", errors="replace").read()) if vtts else ""
    if not text:
        raise ConnectorError("not-found", reason="no-captions", lang=key)
    return text, f"captions:{kind}"


def _parse(argv):
    p = result.ArgParser(prog="utility-youtube-read")
    p.add_argument("--url", required=True)
    p.add_argument("--profile", default="default")
    p.add_argument("--lang")
    p.add_argument("--max", type=int, default=3)
    p.add_argument("--force", action="store_true")
    p.add_argument("--no-whisper", action="store_true")
    p.add_argument("--model", default="base")
    return p.parse_args(argv)


def _run(argv, env):
    try:
        return _read(argv, env)
    except ConnectorError:
        raise
    except MechanicError as e:
        raise _bad(e.code.lower(), **{k: v for k, v in e.extra.items() if k != "reason"})


def _read(argv, env):
    a = _parse(argv)
    listing = _channel_url(a.url)
    source = None if listing else _video_url(a.url)
    profile = a.profile if ":" in a.profile else f"{PROVIDER}:{a.profile}"
    if not profile.startswith(PROVIDER + ":"):
        raise _bad("profile provider must be youtube", profile=a.profile)
    connector.normalize_item("", source or listing, profile)
    ingest = os.path.join(vault_io.vault_root(env), OUT)
    if not os.path.isdir(ingest):
        raise _bad("_ingest/ missing")
    if source:
        return _video(a, source, profile, ingest)
    return _channel(a, listing, profile, ingest)


def _channel(a, listing, profile, ingest):
    """Newest unseen uploads (<= --max) through the single-video path; a failing video is skipped and reported, none succeeding re-raises the first error."""
    if a.max < 1:
        raise _bad("bad-max", max=a.max)
    start = _clock()
    with tempfile.TemporaryDirectory(prefix="gilberto-yt-") as tmp:
        try:
            info = json.loads(_ytdlp(["--skip-download", "--flat-playlist", "--dump-single-json", "--playlist-end", str(LIST_LIMIT), "--no-warnings", listing], tmp))
        except ValueError:
            raise _bad("yt-dlp returned unreadable channel listing")
    entries = info.get("entries") if isinstance(info, dict) else None
    ids = []
    for e in entries if isinstance(entries, list) else []:
        vid = e.get("id") if isinstance(e, dict) else None
        if isinstance(vid, str) and re.fullmatch(r"[A-Za-z0-9_-]{6,32}", vid) and vid not in ids:
            ids.append(vid)
    state = connector.load_state(os.path.join(ingest, STATE))
    seen = lambda vid: vid in state.get(f"https://www.youtube.com/watch?v={vid}", {}).get("fetched", [])
    items, errors = [], []
    for vid in [i for i in ids if a.force or not seen(i)][: a.max]:
        if _clock() - start > BUDGET:
            result.log(f"budget {BUDGET}s spent; remaining videos next run")
            break
        try:
            items += _video(a, f"https://www.youtube.com/watch?v={vid}", profile, ingest)
        except ConnectorError as e:
            result.log(f"skipped {vid}: {e.code}")
            errors.append(e)
    if errors and not items and len(errors) == min(len(ids), a.max):
        raise errors[0]
    return items


def _video(a, source, profile, ingest):
    state_path = os.path.join(ingest, STATE)
    state = connector.load_state(state_path)
    with tempfile.TemporaryDirectory(prefix="gilberto-yt-") as tmp:
        try:
            info = json.loads(_ytdlp(["--skip-download", "--dump-single-json", "--no-playlist", "--no-warnings", source], tmp))
        except ValueError:
            raise _bad("yt-dlp returned unreadable metadata")
        vid = str(info.get("id") or "") if isinstance(info, dict) else ""
        if not vid:
            raise _bad("yt-dlp metadata has no id")
        if vid in state.get(source, {}).get("fetched", []) and not a.force:
            result.log("skipped (idempotent)")
            return []
        try:
            text, origin = _captions(source, info, a.lang, tmp)
        except ConnectorError as e:
            if e.extra.get("reason") != "no-captions" or a.no_whisper:
                raise
            if a.model not in MODELS:
                raise _bad("bad-model", model=a.model)
            text, origin = _transcribe(_audio(source, vid, tmp), model=a.model, lang=a.lang), f"whisper:{a.model}"
    title = str(info.get("title") or "").strip()
    path, exists = _target(ingest, _slug(title) or _slug(vid) or "video", source)
    rel = f"{OUT}/{os.path.basename(path)}"
    created = None
    if exists:
        with open(path, encoding="utf-8") as f:
            created = frontmatter.parse(f.read())[0].get("created")
    md = frontmatter.dump({"title": title or vid, "transcript": origin}, (f"# {title}\n\n" if title else "") + text + "\n")
    out = connector.normalize_item(md, source, profile, created=created)
    connector.new_items(state, source, [{"id": vid}])
    with Transaction() as tx:
        tx.mkdir(os.path.dirname(state_path))
        if not exists or a.force:
            tx.write(path, out)
        connector.save_state(state_path, state)
    return [{"id": vid, "path": rel}] if not exists or a.force else []


def main(argv=None, env=None):
    return connector.run_utility(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
