import os
import shutil
from datetime import date

import pytest
from projects_ri_helpers import END, START, mtimes, put, tree

TODAY = date.today().isoformat()
PILLAR = "projects/projects.md"
VENTURE = "projects/venture/venture.md"

PILLAR_BLOCK = f"""{START}
## Subs

- [[projects/editorial/editorial|editorial]] (1)
- [[projects/empty/empty|empty]] (0)
- [[projects/venture/venture|venture]] (4)

## Uncategorized

- [[projects/_uncategorized/u1|u1]]
{END}"""

VENTURE_BLOCK = f"""{START}
- [[projects/venture/both|both]]
- [[projects/venture/e1|e1]]
- [[projects/venture/e2|e2]]
- [[projects/venture/p/p|p]]
{END}"""


def block(text):
    return text[text.index(START) : text.index(END) + len(END)]


def test_ac1_pillar_block_golden(refresh, pvault):
    code, out, _ = refresh()
    assert code == 0 and out["status"] == "ok" and out["errors"] == []
    assert block((pvault / PILLAR).read_text()) == PILLAR_BLOCK
    assert PILLAR in out["written"]


def test_ac1_sub_block_golden_flat_wins(refresh, pvault):
    refresh()
    assert block((pvault / VENTURE).read_text()) == VENTURE_BLOCK
    assert "[[projects/editorial/m1|m1]]" in (pvault / "projects/editorial/editorial.md").read_text()


def test_ac1_excluded_never_listed(refresh, pvault):
    refresh()
    text = (pvault / PILLAR).read_text() + (pvault / VENTURE).read_text()
    for bad in ("_other", "Bad_Dir", ".hid", "loose", "notes", "hidden", "draft", "both/both"):
        assert bad not in text
    assert "venture|venture" not in (pvault / VENTURE).read_text()


def test_ac1_stdout_shape(refresh):
    _, out, _ = refresh()
    assert set(out) >= {"status", "written", "skipped", "errors"}
    assert set(out["written"]) == {PILLAR, VENTURE, "projects/editorial/editorial.md", "projects/empty/empty.md"}


def test_ac1_no_uncategorized_section_when_absent(refresh, pvault):
    shutil.rmtree(pvault / "projects/_uncategorized")
    refresh()
    assert "Uncategorized" not in (pvault / PILLAR).read_text()


def test_ac1_uncategorized_logged(refresh):
    assert "_uncategorized" in refresh()[2]


def test_sort_is_codepoint(refresh, pvault):
    for e in ("bx", "Zx", "ax"):
        put(pvault, f"projects/editorial/{e}.md")
    refresh()
    text = (pvault / "projects/editorial/editorial.md").read_text()
    assert text.index("|Zx]") < text.index("|ax]") < text.index("|bx]") < text.index("|m1]")


def test_ac2_missing_notes_created(refresh, pvault):
    refresh()
    text = (pvault / "projects/editorial/editorial.md").read_text()
    assert text.startswith(f'---\ntype: "projects-index"\ncreated: "{TODAY}"\nupdated: "{TODAY}"\n---\n\n# editorial\n')
    assert text.endswith(END + "\n")


def test_ac2_existing_note_only_block_and_updated_change(refresh, pvault):
    refresh()
    p = pvault / PILLAR
    p.write_text(p.read_text().replace("mine", "mine\n\n## Mine\n\nkeep"))
    put(pvault, "projects/editorial/m2.md")
    refresh()
    new = p.read_text()
    assert "mine\n\n## Mine\n\nkeep" in new and "(2)" in new and TODAY in new.split("---")[1].split("updated:")[1]
    assert "created: '2026-01-01'" in new


def test_ac2_existing_note_without_markers_appends(refresh, pvault):
    refresh()  # creates; now strip block from projects.md
    p = pvault / PILLAR
    original = "---\ntype: projects-index\ncreated: '2026-01-01'\nupdated: '2026-01-01'\n---\n\n# projects\n\nmine\n"
    p.write_text(original)
    refresh()
    new = p.read_text()
    assert new.startswith("---\ntype: projects-index\ncreated: '2026-01-01'\nupdated: ") and TODAY in new.split("---")[1]
    assert new.split("---", 2)[2].startswith("\n\n# projects\n\nmine\n\n" + START)
    assert "\nmine\n\n" + START in new


def test_ac3_idempotent_rerun(refresh, pvault):
    refresh()
    before, mt = tree(pvault), mtimes(pvault)
    code, out, err = refresh()
    assert code == 0 and out["written"] == [] and PILLAR in out["skipped"]
    assert "skipped (idempotent)" in err
    assert tree(pvault) == before and mtimes(pvault) == mt


def test_ac3_changed_sub_rewrites_only_its_notes(refresh, pvault):
    refresh()
    put(pvault, "projects/editorial/m2.md")
    mt = mtimes(pvault)
    _, out, _ = refresh()
    assert sorted(out["written"]) == ["projects/editorial/editorial.md", PILLAR]
    now = mtimes(pvault)
    assert sorted(k for k in now if now[k] != mt[k] and k.endswith(".md")) == ["projects/editorial/editorial.md", PILLAR]


def test_ac3_changed_sub_entity_not_in_count_leaves_pillar(refresh, pvault):
    refresh()
    p = pvault / "projects/editorial/m1.md"
    p.write_text("changed\n")
    _, out, _ = refresh()
    assert out["written"] == []


def test_ac4_empty_sub(refresh, pvault):
    refresh()
    assert block((pvault / "projects/empty/empty.md").read_text()) == f"{START}\n_no entities_\n{END}"


def test_ac4_no_subs(refresh, tmp_path):
    root = tmp_path / "v2"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    refresh(root=root)
    assert f"{START}\n## Subs\n\n_no subs_\n{END}" in (root / PILLAR).read_text()


@pytest.mark.parametrize("text", [f"{START}\nx\n", f"x\n{END}\n", f"{END}\n{START}\n", f"{START}\n{END}\n{START}\n{END}\n"])
def test_invalid_index_markers(refresh, pvault, text):
    (pvault / VENTURE).write_text(text)
    before = tree(pvault)
    code, out, _ = refresh()
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INDEX" and out["errors"][0]["path"] == VENTURE
    assert tree(pvault) == before


def test_invalid_encoding(refresh, pvault):
    (pvault / VENTURE).write_bytes(b"\xff\xfe\x00bad")
    before = tree(pvault)
    code, out, _ = refresh()
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING" and tree(pvault) == before


def test_pillar_not_found(refresh, tmp_path):
    root = tmp_path / "v3"
    root.mkdir()
    code, out, _ = refresh(root=root)
    assert code == 1 and out["errors"][0]["code"] == "PILLAR_NOT_FOUND"


def test_invalid_args(refresh, pvault):
    before = tree(pvault)
    code, out, _ = refresh("--bogus")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS" and tree(pvault) == before


def test_write_failure_rolls_back(refresh, pvault, monkeypatch):
    refresh()
    put(pvault, "projects/editorial/m2.md")
    put(pvault, "projects/new/n1.md")
    before = tree(pvault)
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("disk full")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    code, out, _ = refresh()
    monkeypatch.setattr(os, "replace", real)
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and out["errors"][0]["rolledBack"] is True and len(calls) >= 2
    assert tree(pvault) == before


def test_ac2_bytes_outside_block_stable_crlf(refresh, pvault):
    refresh()
    p = pvault / "projects/editorial/editorial.md"
    head, tail = "---\r\ntype: projects-index\r\n---\r\n\r\n# editorial\r\n\r\n", "\r\n\r\nuser tail\r\n"
    p.write_bytes((head + START + "\r\nold\r\n" + END + tail).encode())
    refresh()
    raw = p.read_bytes().decode()
    assert raw.startswith(head.replace("---\r\n\r\n", "---\r\n\r\n").split("type")[0]) and raw.endswith(tail)
    assert "[[projects/editorial/m1|m1]]" in raw
