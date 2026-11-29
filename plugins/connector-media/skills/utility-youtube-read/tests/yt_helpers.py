import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "script.py"
sys.path.insert(0, str(HERE.parents[3] / "gilberto-core" / "skills"))
URL = "https://www.youtube.com/watch?v=abc123XYZ_-"
SOURCE = "https://www.youtube.com/watch?v=abc123XYZ_-"


def fixture(name):
    return (HERE / "fixtures" / name).read_text()


def info(**kw):
    base = {"id": "abc123XYZ_-", "title": "My Talk: Slow Mornings!", "language": "en", "subtitles": {}, "automatic_captions": {"en": [{"ext": "vtt"}]}}
    return {**base, **kw}


class Ytdlp:
    """Stub yt-dlp runner: `-f bestaudio` call writes <id>.<audio> in cwd (none if audio=None); metadata call -> `meta`; subtitle call writes `vtt` as <id>.<lang>.vtt in cwd. `fail` -> (code, stderr)."""

    def __init__(self, meta=None, vtt=None, fail=None, audio="m4a"):
        self.audio = audio
        self.meta = info() if meta is None else meta
        self.vtt = fixture("auto.vtt") if vtt is None else vtt
        self.fail = list(fail or [])
        self.calls = []

    def __call__(self, argv, cwd, timeout):
        self.calls.append(argv)
        if self.fail:
            f = self.fail.pop(0)
            if f is not None:
                if isinstance(f, Exception):
                    raise f
                return f[0], "", f[1]
        if "--dump-single-json" in argv:
            return 0, json.dumps(self.meta), ""
        if "bestaudio" in argv:
            if self.audio:
                (Path(cwd) / f"{self.meta['id']}.{self.audio}").write_bytes(b"audio")
            return 0, "", ""
        lang = argv[argv.index("--sub-langs") + 1]
        (Path(cwd) / f"{self.meta['id']}.{lang}.vtt").write_text(self.vtt)
        return 0, "", ""
