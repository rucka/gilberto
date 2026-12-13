import hashlib
import json
import os
import re
import sys
import unicodedata

_HERE = os.path.dirname(os.path.abspath(__file__))


def _core_skills():
    """Core skills dir (hosts `_lib`): `$GILBERTO_CORE_SKILLS`, else the sibling `gilberto-core` plugin."""
    for d in (os.environ.get("GILBERTO_CORE_SKILLS"), os.path.join(_HERE, "..", "..", "..", "gilberto-core", "skills")):
        if d and os.path.isfile(os.path.join(d, "_lib", "connector.py")):
            return d


_core = _core_skills()
if _core:
    sys.path.insert(0, _core)
sys.path.insert(0, os.path.join(_HERE, ".."))
try:
    from _lib import connector, frontmatter, result, vault_io  # noqa: E402
    from _lib.atomic_write import Transaction  # noqa: E402
    from _lib.connector import ConnectorError  # noqa: E402
    from _lib.result import MechanicError  # noqa: E402
    from _media import whisper  # noqa: E402
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "core _lib not found (set GILBERTO_CORE_SKILLS)"}]}))
    sys.exit(1)

PROVIDER = "local"
OUT = "_ingest"
STATE = ".video-transcript/_state.json"
STATE_KEY = "local"
EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm", ".m4a", ".mp3", ".wav")
_transcribe = whisper.transcribe  # tests replace it


def _bad(reason, **extra):
    return ConnectorError("provider", reason=reason, **extra)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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


def _parse(argv):
    p = result.ArgParser(prog="utility-video-transcript")
    p.add_argument("--file", required=True)
    p.add_argument("--profile", default="default")
    p.add_argument("--lang")
    p.add_argument("--model", default=whisper.DEFAULT_MODEL)
    p.add_argument("--force", action="store_true")
    return p.parse_args(argv)


def _run(argv, env):
    try:
        return _transcribe_file(argv, env)
    except ConnectorError:
        raise
    except MechanicError as e:
        raise _bad(e.code.lower(), **{k: v for k, v in e.extra.items() if k != "reason"})


def _transcribe_file(argv, env):
    a = _parse(argv)
    if a.model not in whisper.MODELS:
        raise _bad("bad-model")
    source = os.path.abspath(a.file)
    if not os.path.isfile(source):
        raise ConnectorError("not-found", reason="file not found")
    if os.path.splitext(source)[1].lower() not in EXTENSIONS:
        raise _bad("unsupported-extension")
    profile = a.profile if ":" in a.profile else f"{PROVIDER}:{a.profile}"
    if not profile.startswith(PROVIDER + ":"):
        raise _bad("profile provider must be local", profile=a.profile)
    connector.normalize_item("", source, profile)
    ingest = os.path.join(vault_io.vault_root(env), OUT)
    if not os.path.isdir(ingest):
        raise _bad("_ingest/ missing")
    try:
        digest = _sha256(source)
    except OSError:
        raise ConnectorError("not-found", reason="file unreadable")
    state_path = os.path.join(ingest, STATE)
    state = connector.load_state(state_path)
    if digest in state.get(STATE_KEY, {}).get("fetched", []) and not a.force:
        result.log("skipped (idempotent)")
        return []
    text = _transcribe(source, model=a.model, lang=a.lang)
    title = os.path.splitext(os.path.basename(source))[0]
    path, exists = _target(ingest, _slug(title) or "video", source)
    created = None
    if exists:
        with open(path, encoding="utf-8") as f:
            created = frontmatter.parse(f.read())[0].get("created")
    md = frontmatter.dump({"title": title, "transcript": f"whisper:{a.model}"}, f"# {title}\n\n{text}\n")
    out = connector.normalize_item(md, source, profile, created=created)
    connector.new_items(state, STATE_KEY, [{"id": digest}])
    with Transaction() as tx:
        tx.mkdir(os.path.dirname(state_path))
        tx.write(path, out)
        connector.save_state(state_path, state)
    return [{"id": digest, "path": f"{OUT}/{os.path.basename(path)}"}]


def main(argv=None, env=None):
    return connector.run_utility(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
