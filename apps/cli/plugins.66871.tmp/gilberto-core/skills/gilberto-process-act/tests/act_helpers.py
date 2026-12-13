import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
NOW = "2026-03-05T10:15:00"
DAY = "journey/2026/03/2026-03-05.md"
DAY_TEMPLATE = '---\ntype: "journey-day"\ntopics: []\nscope: "journey"\ndescription: "Daily journey note"\n---\n\n# day\n\n## Briefing\n\n## Summary\n\n## Links\n'
LINKS = "<!-- gilberto:day-links -->\n_no entities_\n<!-- /gilberto:day-links -->"
FAKE = '''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if "--exit" in sys.argv:
    sys.exit(2)
if "--badjson" in sys.argv:
    print("not json")
elif "--errors" in sys.argv:
    print(json.dumps({"errors": [{"code": "provider"}]}))
    sys.exit(1)
elif "--errors0" in sys.argv:
    print(json.dumps({"errors": [{"code": "soft"}]}))
else:
    print(json.dumps({"items": [{"id": "1"}]}))
'''


def intention(**kw):
    base = {"id": "i-1", "action": "fetch feed", "utility": "utility-fake", "params": {"url": "https://x.test/feed"}}
    base.update(kw)
    return json.dumps({k: v for k, v in base.items() if v is not None})


def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return p
