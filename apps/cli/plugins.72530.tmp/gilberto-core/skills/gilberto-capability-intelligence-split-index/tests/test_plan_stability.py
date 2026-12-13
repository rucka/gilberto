from si_helpers import load

si = load()

DATED = [f"2024-01-0{d}-a" for d in (1, 2, 3, 4)]
A = DATED + ["20240101-a"]
B = A + ["20240102-a", "20240103-a", "20240104-a"]


def sets(node, out=None):
    """-> {key: frozenset of entities under it}, walking the whole plan."""
    out = {} if out is None else out
    items = node.items() if isinstance(node, dict) else []
    for k, v in items:
        out[k] = frozenset(ents(v))
        sets(v, out)
    return out


def ents(node):
    if isinstance(node, dict):
        return [e for v in node.values() for e in ents(v)]
    if isinstance(node, list):
        return list(node)
    return [node]


def dated_keys(tree):
    return {k: s for k, s in sets(tree).items() if s <= set(DATED)}


def test_dated_bucket_keeps_name_when_undated_set_grows():
    a, b = dated_keys(si.plan(A, 3)[0]), dated_keys(si.plan(B, 3)[0])
    assert a and a == b


def test_no_key_reassigned_to_different_entity_set_for_unchanged_bucket():
    a, b = sets(si.plan(A, 3)[0]), sets(si.plan(B, 3)[0])
    moved = [k for k, s in dated_keys(si.plan(A, 3)[0]).items() if b.get(k) != s]
    assert moved == [] and set(DATED) in a.values()


def test_dated_bucket_name_independent_of_which_undated_keys_exist():
    base = dated_keys(si.plan(DATED + ["20240101-a"], 3)[0])
    for extra in (["20240102-a"], ["2-x", "20-y"], ["20240102-a", "20240103-a", "20240104-a"]):
        assert dated_keys(si.plan(DATED + ["20240101-a"] + extra, 3)[0]) == base


def test_control_unique_keys_entities_once_after_growth():
    tree, bad = si.plan(B, 3)
    keys = []

    def walk(n):
        for k, v in (n.items() if isinstance(n, dict) else []):
            keys.append(k)
            walk(v)

    walk(tree)
    assert bad == set() and len(keys) == len(set(keys)) and sorted(ents(tree)) == sorted(B)


def test_control_undated_bucket_keeps_name_when_dated_set_grows():
    undated = ["20240101-a", "20240102-a", "20240103-a", "20240104-a"]
    before = {k: s for k, s in sets(si.plan(undated, 3)[0]).items()}
    after = sets(si.plan(undated + DATED, 3)[0])
    assert before and all(after.get(k) == s for k, s in before.items())
