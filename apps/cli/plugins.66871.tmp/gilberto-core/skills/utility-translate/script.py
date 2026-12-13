import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib.result import ArgParser, MechanicError, log  # noqa: E402

MAX_BYTES = 100_000
CJK = "\u3000-\u303f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef\u2014\u2018-\u201f\u2026"
SPANS = (
    ("code", r"```.*?```|`[^`\n]+`"),
    ("wikilink", r"\[\[[^\]\n]+\]\]"),
    ("url", rf"https?://[^\s<>\]\){CJK}]*[^\s<>\]\).,;:!?'\"{CJK}]"),
    ("email", r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("mention", r"(?<![\w@])@\w[\w.-]*\w|(?<![\w@])@\w"),
)
SPAN_RE = re.compile("|".join(f"(?P<{k}>{rx})" for k, rx in SPANS), re.S)
LANG_RE = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,3}", re.I | re.A)


def extract(text):
    return [{"kind": m.lastgroup, "text": m.group(), "start": m.start(), "end": m.end()} for m in SPAN_RE.finditer(text)]


def _lang(v):
    if not isinstance(v, str) or not LANG_RE.fullmatch(v):
        raise MechanicError("INVALID_LANG", input=v)
    return v.lower()


def _check(text, name):
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise MechanicError("INVALID_ENCODING", input=name)
    if not text.strip():
        raise MechanicError("INVALID_ARGS", detail=f"{name} is empty")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise MechanicError("INVALID_ARGS", detail=f"{name} exceeds {MAX_BYTES} bytes")
    return text


def _stdin():
    try:
        return sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", input="stdin")


def _run(argv):
    p = ArgParser(prog="utility-translate", allow_abbrev=False)
    p.add_argument("command", choices=["extract", "verify"])
    p.add_argument("--to")
    p.add_argument("--from", dest="src")
    p.add_argument("--text")
    p.add_argument("--translated")
    a = p.parse_args(argv)
    if a.to is None:
        raise MechanicError("INVALID_ARGS", detail="--to required")
    to = _lang(a.to)
    src = "auto" if a.src is None else _lang(a.src)
    if a.command == "verify" and a.translated is None:
        raise MechanicError("INVALID_ARGS", detail="--translated required")
    text = _check(a.text if a.text is not None else _stdin(), "text")
    spans = extract(text)
    if a.command == "extract":
        return {"status": "ok", "text": text, "protected": spans, "from": src, "to": to}
    translated = _check(a.translated, "translated")
    have = Counter(s["text"] for s in spans)
    got = Counter(s["text"] for s in extract(translated))
    missing = [s for s, n in have.items() if got[s] < n]
    if missing:
        raise MechanicError("PROTECTED_SPAN_LOST", missing=missing)
    return {"status": "ok", "text": translated, "protected": extract(translated), "to": to}


def main(argv=None):
    try:
        out = _run(sys.argv[1:] if argv is None else argv)
        print(json.dumps(out, ensure_ascii=False))
        return 0
    except MechanicError as e:
        log(f"error: {e.code}")
        print(json.dumps({"status": "error", "errors": [e.as_dict()]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
