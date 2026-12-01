import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "script.py"

LINK_DAY_STUB = '''#!/usr/bin/env python3
import json, os, sys
date = sys.argv[1].split("=", 1)[1]
if os.environ.get("STUB_FAIL"):
    print(json.dumps({"status": "error", "written": [], "skipped": [], "errors": [{"code": "STUB_BOOM"}]}))
    sys.exit(1)
y, m, _ = date.split("-")
d = os.path.join(os.environ["GILBERTO_ROOT"], "journey", y, m)
os.makedirs(d, exist_ok=True)
p = os.path.join(d, date + ".md")
if not os.path.exists(p):
    open(p, "w").write("---\\ntype: day\\ncreated: '%s'\\nupdated: '%s'\\n---\\n\\n# %s\\n\\n## Links\\n\\n- x\\n" % (date, date, date))
print(json.dumps({"status": "ok", "written": [], "skipped": [], "errors": []}))
'''

NOW = "2026-03-05T10:15:00"
DAY = "journey/2026/03/2026-03-05.md"
CURSOR = "journey/.capture.json"


def turn(role, content, **extra):
    return json.dumps({"type": role, "message": {"role": role, "content": content}, **extra})


def transcript(path, lines):
    Path(path).write_text("\n".join(lines) + "\n")
    return str(path)


SAMPLE = [
    turn("user", "hello there", sessionId="sess-1"),
    turn("assistant", [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "hi!"}, {"type": "tool_use", "name": "x", "input": {}}]),
    turn("user", [{"type": "tool_result", "content": "secret"}]),
    "{not json",
    json.dumps({"type": "system", "content": "sys"}),
]
