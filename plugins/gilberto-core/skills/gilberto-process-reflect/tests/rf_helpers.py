from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "script.py"
SEED = Path(__file__).resolve().parents[5] / "packages" / "vault-bootstrap" / "seed" / "anatomy" / "playbooks" / "reflect" / "day" / "core.md"
NOW = "2026-03-05T22:00:00"
DAY = "journey/2026/03/2026-03-05.md"
E1, E2 = "intelligence/ai/blog/one", "intelligence/ai/blog/two"

LINK_DAY_STUB = '''#!/usr/bin/env python3
import json, os, sys
date = sys.argv[1].split("=", 1)[1]
y, m, _ = date.split("-")
d = os.path.join(os.environ["GILBERTO_ROOT"], "journey", y, m)
os.makedirs(d, exist_ok=True)
p = os.path.join(d, date + ".md")
w = []
if not os.path.exists(p):
    links = "".join("- [[%s|x]]\\n" % e for e in filter(None, os.environ.get("STUB_ENTITIES", "").split(",")))
    open(p, "w").write("---\\ntype: journey-day\\ncreated: '%s'\\nupdated: '%s'\\n---\\n\\n# %s\\n\\n## Summary\\n\\n## Links\\n\\n<!-- gilberto:day-links -->\\n%s<!-- /gilberto:day-links -->\\n" % (date, date, date, links))
    w = ["journey/%s/%s/%s.md" % (y, m, date)]
print(json.dumps({"status": "ok", "written": w, "skipped": [], "errors": []}))
'''
EVOLVE_STUB = '''#!/usr/bin/env python3
import json, os
open(os.path.join(os.environ["GILBERTO_ROOT"], "evolve.calls"), "a").write("x\\n")
print(json.dumps({"status": "ok", "written": [], "skipped": ["skipped (idempotent)"], "errors": []}))
'''
