import sys
from pathlib import Path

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


def test_plain_lang_unchanged(mod, run, media, monkeypatch):
    m = Model()
    monkeypatch.setattr(real_whisper, "_model_factory", lambda name: m)
    mod._transcribe = real_whisper.transcribe
    assert run(f"--file={media}", "--lang=it")[0] == 0 and m.langs == ["it"]
