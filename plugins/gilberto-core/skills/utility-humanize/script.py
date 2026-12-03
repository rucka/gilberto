import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib.result import ArgParser, MechanicError, log  # noqa: E402

MAX_BYTES = 100_000
DEFAULT_TONE = "neutral first-person"
SPANS = (
    ("code", r"```.*?```|`[^`\n]+`"),
    ("wikilink", r"\[\[[^\]\n]+\]\]"),
    ("url", r"https?://[^\s<>\]\)]*[^\s<>\]\).,;:!?'\"]"),
    ("mention", r"(?<![\w@])@\w[\w.-]*\w|(?<![\w@])@\w"),
    ("email", r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("date", r"(?<![\w.])(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.]\d{1,2}[/.]\d{4})(?![\w])"),
    ("number", r"(?:(?<![\w\-−–])[-+−–]|(?<!\w))[^\W\d_]*\d+(?:[-/.:,]\d+)*"),
)
ADDR_NUM_RE = re.compile(r"(?<!\w)\d+(?:[-/.:,]\d+)*")
SPAN_RE = re.compile("|".join(f"(?P<{k}>{rx})" for k, rx in SPANS), re.S)
TONE_RE = re.compile(r"^## Tone[ \t]*\n(.*?)(?=^## |\Z)", re.S | re.M)


def extract(text):
    out = []
    for m in SPAN_RE.finditer(text):
        if m.lastgroup == "email":
            out += [{"kind": "number", "text": n.group(), "start": m.start() + n.start(), "end": m.start() + n.end()} for n in ADDR_NUM_RE.finditer(m.group())]
        else:
            out.append({"kind": m.lastgroup, "text": m.group(), "start": m.start(), "end": m.end()})
    return out


def tone(env):
    root = env.get("GILBERTO_ROOT")
    try:
        with open(os.path.join(root, "anatomy", "preferences.md"), encoding="utf-8") as f:
            m = TONE_RE.search(f.read())
    except (TypeError, OSError, UnicodeDecodeError):
        m = None
    body = m.group(1).strip() if m else ""
    return (body, "preferences") if body else (DEFAULT_TONE, "default")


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


def _run(argv, env):
    p = ArgParser(prog="utility-humanize")
    p.add_argument("command", choices=["extract", "verify"])
    p.add_argument("--text")
    p.add_argument("--polished")
    a = p.parse_args(argv)
    if a.command == "verify" and a.polished is None:
        raise MechanicError("INVALID_ARGS", detail="--polished required")
    text = _check(a.text if a.text is not None else _stdin(), "text")
    spans = extract(text)
    if a.command == "extract":
        t, src = tone(env)
        return {"status": "ok", "text": text, "protected": spans, "tone": t, "tone_source": src}
    polished = _check(a.polished, "polished")
    have = Counter(s["text"] for s in spans)
    got = Counter(s["text"] for s in extract(polished))
    missing = [s for s, n in have.items() if got[s] < n]
    if missing:
        raise MechanicError("PROTECTED_SPAN_LOST", missing=missing)
    return {"status": "ok", "text": polished, "protected": extract(polished)}


def main(argv=None, env=None):
    try:
        out = _run(sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
        print(json.dumps(out, ensure_ascii=False))
        return 0
    except MechanicError as e:
        log(f"error: {e.code}")
        print(json.dumps({"status": "error", "errors": [e.as_dict()]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
