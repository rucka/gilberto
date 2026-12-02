import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
START, END = "<!-- gilberto:briefing -->", "<!-- /gilberto:briefing -->"
CORE = '---\nevent: "morning-briefing"\ntriggers: [{"event": "morning-briefing"}]\ndispatch_to: ["gilberto-capability-intelligence-summarize"]\nsilence_learned: []\n---\n\n# Morning\n'
NOTE = "---\ntype: journey-day\ncreated: '2026-07-10'\nupdated: '2026-07-10'\n---\n\n# 2026-07-10\n\n## Summary\n\nreflect text\n\n## Tasks\n\n- t\n"


def put(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="")
    return p


def playbook(root, name="core", dispatch=("gilberto-capability-intelligence-summarize",)):
    fm = f'---\nevent: "morning-briefing"\ntriggers: [{{"event": "morning-briefing"}}]\ndispatch_to: {json.dumps(list(dispatch))}\nsilence_learned: []\n---\n\nbody\n'
    return put(root, f"anatomy/playbooks/surface/morning-briefing/{name}.md", fm)


def note_rel(d="2026-07-10"):
    return f"journey/{d[:4]}/{d[5:7]}/{d}.md"
