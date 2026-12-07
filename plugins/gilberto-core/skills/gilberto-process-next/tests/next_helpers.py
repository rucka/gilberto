from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "script.py"
NOW = "2026-03-05"


def note(root, day, body):
    y, m, _ = day.split("-")
    p = root / "journey" / y / m / f"{day}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\ntype: journey-day\n---\n\n{body}")
    return str(p.relative_to(root))
