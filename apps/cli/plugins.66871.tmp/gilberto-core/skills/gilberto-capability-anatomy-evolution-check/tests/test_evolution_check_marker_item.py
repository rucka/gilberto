from evo_helpers import ent, note_rel, put

START, END = "<!-- gilberto:evolve -->", "<!-- /gilberto:evolve -->"
N10 = note_rel(10)
D = "--date=2026-07-10"


def seed_tags(root, tag="ai", count=3, folder="_uncategorized"):
    for i in range(count):
        put(root, f"intelligence/{folder}/s/e{i}.md", ent([tag, "other"] if i else [tag]))


def note(root, day=10):
    return (root / note_rel(day)).read_text()


def block(text):
    return text[text.index(START) : text.index(END) + len(END)]

TAIL = '<!-- gilberto:evolve-item {"seed":"intelligence","slug":"ai"} -->\n  - [x] accept\n  - [ ] reject'


def _edit(evo_vault, evolve, old, new):
    seed_tags(evo_vault)
    evolve(D)
    p = evo_vault / N10
    p.write_text(p.read_text().replace(old, new))
    p.write_text(p.read_text().replace("  - [ ] accept", "  - [x] accept"))


def _assert_kept(evo_vault, evolve, item):
    assert item in note(evo_vault)
    _, out, err = evolve(D)
    assert out["applied"] == [] and "INVALID_PROPOSAL" in err and out["status"] == "ok"
    assert item in block(note(evo_vault))


def test_marker_line_failing_item_regex_count_kept(evo_vault, evolve):
    _edit(evo_vault, evolve, "— 3 <!--", "— three <!--")
    _assert_kept(evo_vault, evolve, "- topic `ai` — three " + TAIL)


def test_marker_line_failing_item_regex_no_backticks_kept(evo_vault, evolve):
    _edit(evo_vault, evolve, "- topic `ai` —", "- topic ai —")
    _assert_kept(evo_vault, evolve, "- topic ai — 3 " + TAIL)
