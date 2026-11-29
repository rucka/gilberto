import importlib.util
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "gilberto-core" / "skills"))
from _lib.connector import ConnectorError  # noqa: E402


@pytest.fixture
def w():
    spec = importlib.util.spec_from_file_location("media_whisper", HERE.parent / "whisper.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Seg:
    def __init__(self, text):
        self.text = text


class Model:
    def __init__(self, segs=(), boom=None):
        self.segs, self.boom, self.calls = segs, boom, []

    def transcribe(self, path, language=None):
        self.calls.append((path, language))
        if self.boom:
            raise self.boom

        def gen():
            for s in self.segs:
                yield Seg(s)
            if self.boom is None:
                return

        return iter(list(gen())), object()


def factory(model, seen=None):
    def f(name):
        if seen is not None:
            seen.append(name)
        return model

    return f


def reason(w, **kw):
    with pytest.raises(ConnectorError) as e:
        w.transcribe("x.mp4", **kw)
    assert e.value.code == "provider"
    return e.value.extra["reason"]


def test_models_and_default(w):
    assert w.MODELS == ("tiny", "base", "small", "medium", "large-v3") and w.DEFAULT_MODEL == "base"


def test_happy_joins_and_normalizes_whitespace(w):
    seen, m = [], Model(["  hello \n world", " bye  "])
    w._model_factory = factory(m, seen)
    assert w.transcribe("a.mp4") == "hello world bye"
    assert seen == ["base"] and m.calls == [("a.mp4", None)]


def test_model_and_lang_passthrough(w):
    seen, m = [], Model(["ciao"])
    w._model_factory = factory(m, seen)
    w.transcribe("a.mp4", model="small", lang="it")
    assert seen == ["small"] and m.calls == [("a.mp4", "it")]


def test_bad_model(w):
    w._model_factory = factory(Model(["x"]))
    assert reason(w, model="huge") == "bad-model"


def test_empty_transcript(w):
    w._model_factory = factory(Model(["  ", ""]))
    assert reason(w) == "empty-transcript"


def test_whisper_missing(w):
    def f(name):
        raise ImportError("no faster_whisper")

    w._model_factory = f
    assert reason(w) == "whisper-missing"


def test_model_unavailable(w):
    def f(name):
        raise OSError("offline")

    w._model_factory = f
    assert reason(w) == "model-unavailable"


def test_transcribe_failed(w):
    w._model_factory = factory(Model(boom=RuntimeError("decode")))
    assert reason(w) == "transcribe-failed"


def test_segment_iteration_failure(w):
    class M:
        def transcribe(self, path, language=None):
            def gen():
                yield Seg("a")
                raise RuntimeError("mid")

            return gen(), None

    w._model_factory = factory(M())
    assert reason(w) == "transcribe-failed"


def test_default_factory_missing_dep_is_whisper_missing(w, monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    assert reason(w) == "whisper-missing"
