from next_helpers import NOW, note

MARK = '<!-- gilberto:evolve-item {"seed":"intelligence","slug":"%s"} -->'
OPEN = "  - [ ] accept\n  - [ ] reject"


def block(*items):
    return "## Summary\n\n<!-- gilberto:evolve -->\n### Evolution proposals\n\n" + "\n".join(items) + "\n<!-- /gilberto:evolve -->\n"


def item(kind, key, subs=OPEN):
    return f"- {kind} `{key}` — 3 {MARK % key}\n{subs}"


def review(out):
    return [o for o in out["options"] if o["source"] == "review"]


def test_pending_item_still_ranked(nxt, nvault):
    note(nvault, "2026-03-05", block(item("topic", "ai")))
    out = review(nxt(f"--date={NOW}")[1])
    assert len(out) == 1 and out[0]["score"] == 67 and "ai" in out[0]["text"]


def test_dedupe_distinguishes_kind_and_key(nxt, nvault):
    note(nvault, "2026-03-04", block(item("topic", "ai"), item("entity", "ai")))
    note(nvault, "2026-03-05", block(item("topic", "cooking")))
    assert len(review(nxt(f"--date={NOW}")[1])) == 3
