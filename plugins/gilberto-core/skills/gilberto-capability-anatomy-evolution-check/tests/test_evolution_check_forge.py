from evo_helpers import ent, note_rel, put

D = "--date=2026-07-10"


def tick_accept(root, kind, key):
    p = root / note_rel(10)
    lines = p.read_text().split("\n")
    for i, line in enumerate(lines):
        if line.startswith(f"- {kind} `{key}`"):
            lines[i + 1] = lines[i + 1].replace("[ ]", "[x]")
    p.write_text("\n".join(lines))


def test_accept_playbook_runs_real_forge(evo_vault, evolve):
    for i in range(3):
        put(evo_vault, f"pulse/item{i}.pdf")
        put(evo_vault, f"pulse/item{i}.pdf.ingest.json", "{}")
    _, out, _ = evolve(D)
    assert out["proposals"] == [{"kind": "playbook", "key": "pulse", "count": 3}]
    tick_accept(evo_vault, "playbook", "pulse")
    _, out, _ = evolve(D)
    assert out["applied"] == [{"kind": "playbook", "key": "pulse", "outcome": "applied"}]
    assert (evo_vault / "anatomy/playbooks/structure/pulse-ingested/core.md").exists()


def test_accept_source_runs_real_forge(evo_vault, evolve):
    for i in range(3):
        put(evo_vault, f"intelligence/news/ingest/u{i}.md", ent(original=f"https://blog.example.com/p/{i}"))
    _, out, _ = evolve(D)
    assert out["proposals"] == [{"kind": "source", "key": "https://blog.example.com", "count": 3}]
    tick_accept(evo_vault, "source", "https://blog.example.com")
    _, out, _ = evolve(D)
    assert out["applied"] == [{"kind": "source", "key": "https://blog.example.com", "outcome": "applied"}]
    regs = list((evo_vault / "anatomy/playbooks/intelligence/sources").glob("*.md"))
    assert regs and any("blog.example.com" in r.read_text() for r in regs)
