import re
from collections import Counter

import pytest
from ri_helpers import END, START, put, tree

PILLAR = "intelligence"
MIXED = ["2024-01-01-a", "2024-01-02-a", "2024-02-01-a", "2024-02-02-a"] + [f"2024010{d}-a" for d in (1, 2, 3, 4)]
LINK = re.compile(r"\[\[([^|\]]+)\|")


def vault(tmp_path, ents, n):
    root = tmp_path / "v"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    put(root, "anatomy/preferences.md", f"# P\n\n## Thresholds\n\n- `index-max-entries: {n}` — x\n")
    for e in ents:
        put(root, f"intelligence/t/s/{e}.md")
    return root


def links(root, rel):
    text = (root / f"{rel}.md").read_text()
    return LINK.findall(text[text.index(START) : text.index(END)])


def reach(root):
    """-> (entities reached from s.md via links, max ENTITY links in one note); every linked bucket note must exist.

    Contract: <=N entity links per note; sibling bucket links may exceed N (sealed ac4/ac5)."""
    seen, most, todo, ents = set(), 0, ["intelligence/t/s/s"], []
    while todo:
        note = todo.pop()
        if note in seen:
            continue
        seen.add(note)
        ls = links(root, note)
        most = max(most, len([x for x in ls if "/_index/" not in x]))
        for link in ls:
            if "/_index/" in link:
                assert (root / f"{link}.md").is_file(), link
                todo.append(link)
            else:
                ents.append(link.rsplit("/", 1)[1])
    return ents, most


def check(refresh, root, ents, n):
    code, out, err = refresh(root=root)
    assert code == 0 and out["errors"] == []
    assert not [p for p, c in Counter(out["written"]).items() if c > 1]
    found, most = reach(root)
    assert sorted(found) == sorted(ents) and most <= n and "unsplittable" not in err
    before = tree(root)
    code, out, _ = refresh(root=root)
    assert out["status"] == "skipped" and out["written"] == [] and tree(root) == before


def test_mixed_iso_compact_no_duplicate_path_all_reachable_idempotent(refresh, tmp_path):
    check(refresh, vault(tmp_path, MIXED, 3), MIXED, 3)


def test_mixed_plus_undated_slug_equal_to_dated_key(refresh, tmp_path):
    ents = ["2024"] + MIXED
    check(refresh, vault(tmp_path, ents, 3), ents, 3)


def test_slug_equal_to_bucket_key_splits_below_n(refresh, tmp_path):
    ents = ["rust"] + [f"rust-{i:03d}" for i in range(250)]
    check(refresh, vault(tmp_path, ents, 200), ents, 200)


def test_unsplittable_logged_replaced_by_split(refresh, tmp_path):
    ents = ["ab", "ab-1", "ab-2", "ab-3"]
    check(refresh, vault(tmp_path, ents, 3), ents, 3)


@pytest.mark.parametrize("n", [3])
def test_dated_slug_equal_to_day_key(refresh, tmp_path, n):
    ents = ["2026-01-05", "2026-01-05-a", "2026-01-05-b", "2026-01-05-c", "2026-01-06-a"]
    check(refresh, vault(tmp_path, ents, n), ents, n)


MONTH = (
    [f"2024-01-0{d}-a" for d in (1, 2, 3, 4)]
    + [f"2024-02-0{d}-a" for d in (1, 2, 3, 4)]
    + [f"2024-01-1{c}" for c in "abcd"]
)


def test_partial_date_undated_month_key_no_duplicate_path_all_reachable_idempotent(refresh, tmp_path):
    check(refresh, vault(tmp_path, MONTH, 3), MONTH, 3)
