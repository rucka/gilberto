import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "gilberto-core" / "skills"))
sys.path.insert(0, str(HERE.parents[1]))
from _media import whisper as real_whisper  # noqa: E402


class Model:
    def __init__(self):
        self.langs = []

    def transcribe(self, path, language=None):
        if language is not None and language not in ("pt", "en", "it", "haw", "yue"):
            raise ValueError(f"{language!r} is not a valid language code")
        self.langs.append(language)

        class Seg:
            text = "ciao mondo"

        return iter([Seg()]), object()


@pytest.fixture
def model(monkeypatch):
    m = Model()
    monkeypatch.setattr(real_whisper, "_model_factory", lambda name: m)
    return m



def test_regional_three_letter_primary(model):
    assert real_whisper.transcribe("a.mp3", "base", "yue-HK") == "ciao mondo" and model.langs == ["yue"]


def test_empty_lang_treated_as_unset(model):
    assert real_whisper.transcribe("a.mp3", "base", "") == "ciao mondo" and model.langs == [None]
