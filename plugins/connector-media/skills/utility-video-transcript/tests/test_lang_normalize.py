import sys
from pathlib import Path

import pytest

from _lib import frontmatter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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


@pytest.mark.parametrize("lang,expected", [("pt-BR", "pt"), ("EN-us", "en"), ("IT", "it"), ("en_US", "en")])
def test_local_file_normalizes_lang_for_whisper(mod, run, root, media, monkeypatch, lang, expected):
    m = Model()
    monkeypatch.setattr(real_whisper, "_model_factory", lambda name: m)
    mod._transcribe = real_whisper.transcribe
    code, out, _ = run(f"--file={media}", f"--lang={lang}")
    assert code == 0 and m.langs == [expected]
    (p,) = sorted((root / "_ingest").glob("*.md"))
    assert frontmatter.parse(p.read_text())[0]["transcript"] == "whisper:base"

