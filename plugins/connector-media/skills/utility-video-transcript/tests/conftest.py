import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "script.py"
sys.path.insert(0, str(HERE.parents[3] / "gilberto-core" / "skills"))


class Transcriber:
    """Fake `_media.whisper.transcribe`: records calls, returns `text` or raises `exc`."""

    def __init__(self, text="local words here", exc=None):
        self.text, self.exc, self.calls = text, exc, []

    def __call__(self, path, model="base", lang=None):
        self.calls.append((path, model, lang))
        if self.exc:
            raise self.exc
        return self.text


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("utility_video_transcript", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._transcribe = Transcriber()
    return m


@pytest.fixture
def tr(mod):
    return mod._transcribe


@pytest.fixture
def root(tmp_path):
    (tmp_path / "_ingest").mkdir()
    return tmp_path


@pytest.fixture
def media(tmp_path):
    d = tmp_path / "media"
    d.mkdir()
    f = d / "My Holiday Clip.mp4"
    f.write_bytes(b"fake-video-bytes")
    return f


@pytest.fixture
def run(mod, root, capsys):
    def go(*argv):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(root)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return go
