"""Local Whisper transcription (faster-whisper, CPU int8) shared by the connector-media utilities."""

import os
import sys

_core = os.environ.get("GILBERTO_CORE_SKILLS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "gilberto-core", "skills")
if os.path.isfile(os.path.join(_core, "_lib", "connector.py")) and _core not in sys.path:
    sys.path.insert(0, _core)
from _lib.connector import ConnectorError  # noqa: E402

MODELS = ("tiny", "base", "small", "medium", "large-v3")
DEFAULT_MODEL = "base"


def _default_factory(name):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="cpu", compute_type="int8")


_model_factory = _default_factory  # tests replace it


def _bad(reason):
    return ConnectorError("provider", reason=reason)


def _primary(lang):
    """pt-BR / PT / pt_BR -> pt; empty -> None."""
    p = (lang or "").replace("_", "-").split("-")[0].strip().lower()
    return p or None


def transcribe(path, model=DEFAULT_MODEL, lang=None):
    """Audio/video file -> plain text; every failure is `provider` with a `reason`."""
    if model not in MODELS:
        raise _bad("bad-model")
    try:
        m = _model_factory(model)
    except ImportError:
        raise _bad("whisper-missing")
    except Exception:
        raise _bad("model-unavailable")
    try:
        segments, _ = m.transcribe(path, language=_primary(lang))
        text = " ".join(" ".join(s.text.split()) for s in segments)
    except Exception:
        raise _bad("transcribe-failed")
    text = " ".join(text.split())
    if not text:
        raise _bad("empty-transcript")
    return text
