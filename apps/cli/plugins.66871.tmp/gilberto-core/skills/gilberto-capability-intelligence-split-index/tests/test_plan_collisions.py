import pytest
from si_helpers import load

si = load()

MIXED = ["2024-01-01-a", "2024-01-02-a", "2024-02-01-a", "2024-02-02-a"] + [f"2024010{d}-a" for d in (1, 2, 3, 4)]
RUST = ["rust"] + [f"rust-{i:03d}" for i in range(250)]


def walk(node, keys, ents):
    if isinstance(node, dict):
        for k, v in node.items():
            keys.append(k)
            walk(v, keys, ents)
    elif isinstance(node, list):
        for v in node:
            walk(v, keys, ents)
    else:
        ents.append(node)


def flat(tree):
    keys, ents = [], []
    walk(tree, keys, ents)
    return keys, ents


def test_mixed_iso_compact_keys_unique_and_entities_once():
    tree, _ = si.plan(MIXED, 3)
    keys, ents = flat(tree)
    assert len(keys) == len(set(keys)) and sorted(ents) == sorted(MIXED)


def test_mixed_iso_compact_idempotent_plan():
    assert si.plan(MIXED, 3) == si.plan(list(reversed(MIXED)), 3)


def test_undated_slug_equal_to_dated_key_keys_unique():
    ents = ["2024"] + MIXED
    tree, _ = si.plan(ents, 3)
    keys, found = flat(tree)
    assert len(keys) == len(set(keys)) and sorted(found) == sorted(ents)


def test_slug_equal_to_bucket_key_still_splits():
    tree, bad = si.plan(RUST, 200)
    keys, ents = flat(tree)
    assert bad == set() and sorted(ents) == sorted(RUST) and len(keys) == len(set(keys))


def test_slug_equal_to_bucket_key_small():
    tree, bad = si.plan(["ab", "ab-1", "ab-2"], 2)
    _, ents = flat(tree)
    assert bad == set() and sorted(ents) == ["ab", "ab-1", "ab-2"]


def test_dated_slug_equal_to_day_key_still_splits():
    ents = ["2026-01-05", "2026-01-05-a", "2026-01-05-b"]
    tree, bad = si.plan(ents, 2)
    _, found = flat(tree)
    assert bad == set() and sorted(found) == ents


@pytest.mark.parametrize("n", [2, 3])
def test_every_slug_listed_exactly_once(n):
    ents = ["ab", "ab-1", "ab-2", "ab-3", "abc", "2024", "2024-01-01-a", "20240101-a"]
    tree, _ = si.plan(ents, n)
    keys, found = flat(tree)
    assert sorted(found) == sorted(ents) and len(keys) == len(set(keys))


MONTH = (
    [f"2024-01-0{d}-a" for d in (1, 2, 3, 4)]
    + [f"2024-02-0{d}-a" for d in (1, 2, 3, 4)]
    + [f"2024-01-1{c}" for c in "abcd"]
)


def test_partial_date_undated_month_key_unique_and_entities_once():
    tree, _ = si.plan(MONTH, 3)
    keys, ents = flat(tree)
    assert len(keys) == len(set(keys)) and sorted(ents) == sorted(MONTH)
