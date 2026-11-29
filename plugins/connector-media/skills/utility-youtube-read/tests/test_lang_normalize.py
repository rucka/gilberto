import importlib.util
import sys
from pathlib import Path

import pytest

from _lib import frontmatter
from yt_helpers import SCRIPT, URL, Ytdlp, info

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS))
from _media import whisper as real_whisper  # noqa: E402


class Model:
    def __init__(self):
        self.langs = []

    def transcribe(self, path, language=None):
        if language is not None and language not in ("pt", "en", "it"):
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


@pytest.fixture
def real_mod():
    spec = importlib.util.spec_from_file_location("utility_youtube_read_real", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._sleep = lambda s: None
    m._runner = Ytdlp(meta=info(subtitles={}, automatic_captions={}))
    return m


@pytest.mark.parametrize("lang,expected", [("pt-BR", "pt"), ("PT", "pt"), ("en-US", "en"), ("pt_BR", "pt")])
def test_fallback_normalizes_lang_for_whisper(real_mod, model, root, capsys, lang, expected):
    code = real_mod.main([f"--url={URL}", f"--lang={lang}"], {"GILBERTO_ROOT": str(root)})
    capsys.readouterr()
    assert code == 0 and model.langs == [expected]
    (p,) = sorted((root / "_ingest").glob("*.md"))
    assert frontmatter.parse(p.read_text())[0]["transcript"] == "whisper:base"

