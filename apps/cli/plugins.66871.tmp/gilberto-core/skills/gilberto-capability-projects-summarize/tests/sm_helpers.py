from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"


def note(created=None, updated=None, title=None, type_="note", tags=None, status=None, body="\n# Heading\n\ntext\n"):
    fm = [f"type: {type_}"]
    for k, v in (("title", title), ("created", created), ("updated", updated), ("status", status)):
        if v is not None:
            fm.append(f'{k}: "{v}"')
    if tags is not None:
        fm.append("tags: [" + ", ".join(tags) + "]")
    return "---\n" + "\n".join(fm) + "\n---\n" + body


def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
