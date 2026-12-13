import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yt_helpers import SCRIPT, Ytdlp


class Transcriber:
    """Fake `_media.whisper.transcribe`: records calls, returns `text` or raises `exc`."""

    def __init__(self, text="whisper words here", exc=None):
        self.text, self.exc, self.calls, self.files = text, exc, [], []

    def __call__(self, path, model="base", lang=None):
        self.calls.append((Path(path).name, model, lang))
        self.files.append(path)
        if self.exc:
            raise self.exc
        return self.text


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("utility_youtube_read", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._sleep = lambda s: None
    m._runner = Ytdlp()
    m._transcribe = Transcriber()
    return m


@pytest.fixture
def root(tmp_path):
    (tmp_path / "_ingest").mkdir()
    return tmp_path


@pytest.fixture
def ytdlp(mod):
    def set_(**kw):
        mod._runner = Ytdlp(**kw)
        return mod._runner

    return set_


@pytest.fixture
def run(mod, root, capsys):
    def go(*argv, env_root=None):
        capsys.readouterr()
        code = mod.main(list(argv), {"GILBERTO_ROOT": str(env_root or root)})
        out = capsys.readouterr()
        return code, json.loads(out.out), out.err

    return go


@pytest.fixture
def tr(mod):
    return mod._transcribe
