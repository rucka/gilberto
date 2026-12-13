from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
DAY_TEMPLATE = '---\ntype: "journey-day"\ntopics: []\nscope: "journey"\ndescription: "Daily journey note"\n---\n\n# day\n\n## Briefing\n\n## Summary\n\n## Links\n'


def put(root, rel, text="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def entity(root, rel, created="2026-03-05", updated=None, type_="projects-note"):
    return put(root, rel, f'---\ntype: "{type_}"\ntopics: []\ncreated: "{created}"\nupdated: "{updated or created}"\n---\n\nbody\n')
