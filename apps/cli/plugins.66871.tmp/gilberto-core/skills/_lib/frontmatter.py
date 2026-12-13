import json
import re

_FM = re.compile(r"\A---\n(.*?)\n---\n?", re.S)


def _value(raw):
    raw = raw.strip()
    try:
        return json.loads(raw)
    except ValueError:
        pass
    if raw.startswith("[") and raw.endswith("]"):
        return [v.strip().strip("'\"") for v in raw[1:-1].split(",") if v.strip()]
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    return raw


def parse(text):
    """-> (frontmatter dict, body). Supports `key: scalar|flow-list` lines."""
    m = _FM.match(text)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        k, sep, v = line.partition(":")
        if sep and not line.startswith((" ", "-", "#")):
            fm[k.strip()] = _value(v)
    return fm, text[m.end():]


def dump(fm, body):
    lines = "\n".join(f"{k}: {json.dumps(v)}" for k, v in fm.items())
    return f"---\n{lines}\n---\n{body}"


_FM_RAW = re.compile(r"\A---(\r?\n)(.*?)(\r?\n)---(\r?\n)?", re.S)


def set_key(text, key, value):
    """Replace/add one frontmatter line, leaving everything else byte-identical."""
    m = _FM_RAW.match(text)
    line = f"{key}: {json.dumps(value)}"
    if not m:
        return f"---\n{line}\n---\n{text}"
    e1, block, e3, e4 = m.group(1), m.group(2), m.group(3), m.group(4)
    pat = re.compile(rf"^{re.escape(key)}:[^\r\n]*", re.M)
    block = pat.sub(lambda _: line, block, count=1) if pat.search(block) else f"{block}{e3}{line}"
    return f"---{e1}{block}{e3}---{e4 or e1}" + text[m.end():]
