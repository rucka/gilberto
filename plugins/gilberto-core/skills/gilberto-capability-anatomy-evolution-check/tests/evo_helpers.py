import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
PLUGINS = SCRIPT.parents[3]
TOPICS = "---\ntype: anatomy-topics\n---\n\n# Topics\n\n| Topic | Description |\n| ----- | ----------- |\n| news | n |\n"
PREFS = "---\ntype: anatomy-preferences\ncreated: '2026-01-01'\nupdated: '2026-01-01'\n---\n\n# Preferences\n\n## Silence\n\nQuiet.\n\n## Thresholds\n\n- `evolve-min-pattern-frequency: 3` — x\n- `evolve-lookback-days: 7` — x\n\n## Cadences\n"
NOTE = "---\ntype: journey-day\ncreated: '2026-07-10'\nupdated: '2026-07-10'\n---\n\n# 2026-07-10\n\n## Summary\n\nreflect text\n\n## Tasks\n\n- t\n"


def put(root, rel, text="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def ent(tags=(), original=None):
    fm = [f"tags: {json.dumps(list(tags))}"] + ([f"original: {json.dumps(original)}"] if original else [])
    return "---\n" + "\n".join(fm) + "\n---\n\nbody\n"


def note_rel(day):
    return f"journey/2026/07/2026-07-{day:02d}.md"


