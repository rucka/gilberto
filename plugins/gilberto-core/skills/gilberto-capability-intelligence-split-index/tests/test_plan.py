import pytest
from si_helpers import load

si = load()
SEED = si.__file__.split("plugins/")[0] + "packages/vault-bootstrap/seed/anatomy/preferences.md"


def prefs(tmp_path, body):
    (tmp_path / "anatomy").mkdir(exist_ok=True)
    (tmp_path / "anatomy/preferences.md").write_text(body)
    return tmp_path


@pytest.mark.parametrize(
    "line,want",
    [
        ("- `index-max-entries: 3` — x", 3),
        ("`index-max-entries: 3`", 3),
        ("index-max-entries: 7", 7),
        ("- index-max-entries: 7", 7),
        ("`index-max-entries: 1`", 1),
        ("`index-max-entries: 0`", 200),
        ("`index-max-entries: -1`", 200),
        ("`index-max-entries: abc`", 200),
        ("`index-max-entries: 2.5`", 200),
        ("", 200),
    ],
)
def test_max_entries_lines(tmp_path, line, want):
    assert si.max_entries(prefs(tmp_path, f"# P\n\n## Thresholds\n\n{line}\n")) == want


def test_max_entries_other_section_ignored(tmp_path):
    assert si.max_entries(prefs(tmp_path, "## Cadences\n\n`index-max-entries: 3`\n\n## Thresholds\n")) == 200


def test_max_entries_missing_file_default_logged(tmp_path, capsys):
    assert si.max_entries(tmp_path) == 200 == si.DEFAULT
    assert "index-max-entries" in capsys.readouterr().err


def test_max_entries_invalid_logged(tmp_path, capsys):
    si.max_entries(prefs(tmp_path, "## Thresholds\n\n`index-max-entries: 0`\n"))
    assert "default 200" in capsys.readouterr().err


def test_max_entries_unreadable_default(tmp_path):
    (tmp_path / "anatomy").mkdir()
    (tmp_path / "anatomy/preferences.md").write_bytes(b"\xff\xfe")
    assert si.max_entries(tmp_path) == 200


def test_max_entries_valid_not_logged(tmp_path, capsys):
    si.max_entries(prefs(tmp_path, "## Thresholds\n\n`index-max-entries: 5`\n"))
    assert capsys.readouterr().err == ""


def test_seed_threshold_is_default(tmp_path):
    import shutil

    (tmp_path / "anatomy").mkdir()
    shutil.copy(SEED, tmp_path / "anatomy/preferences.md")
    assert si.max_entries(tmp_path) == 200
    assert "`index-max-entries: 200`" in (tmp_path / "anatomy/preferences.md").read_text()


def test_plan_within_limit_is_list():
    assert si.plan(["b", "a"], 2) == (["a", "b"], set())
    assert si.plan([], 3) == ([], set())


def test_plan_undated_prefix():
    tree, bad = si.plan(["ab", "ac", "ad", "b1", "b2"], 3)
    assert tree == {"a": ["ab", "ac", "ad"], "b": ["b1", "b2"]} and bad == set()


def test_plan_undated_second_char():
    ents = ["aa1", "aa2", "ab1", "ab2", "b"]
    tree, _ = si.plan(ents, 2)
    assert tree == {"a": {"aa": ["aa1", "aa2"], "ab": ["ab1", "ab2"]}, "b": ["b"]}


def test_plan_dated_ladder():
    ents = [f"2025-12-{d:02d}-x" for d in (1, 2)] + [f"2026-01-0{d}-x" for d in range(1, 4)] + [f"2026-02-0{d}-x" for d in (1, 2)]
    tree, _ = si.plan(ents, 3)
    assert tree["2025"] == ["2025-12-01-x", "2025-12-02-x"]
    assert tree["2026"] == {"2026-01": ["2026-01-01-x", "2026-01-02-x", "2026-01-03-x"], "2026-02": ["2026-02-01-x", "2026-02-02-x"]}


def test_plan_dated_day_then_char():
    ents = [f"2026-01-05-{c}" for c in "abc"] + ["2026-01-06-a"]
    tree, bad = si.plan(ents, 2)
    day = {"2026-01-05-": {f"2026-01-05-{c}": [f"2026-01-05-{c}"] for c in "abc"}}
    assert tree == {"2026": {"2026-01": {"2026-01-05": day, "2026-01-06": ["2026-01-06-a"]}}} and bad == set()


def test_plan_dated_exceeds_day_splits_by_char():
    ents = [f"2026-01-05-{c}{i}" for c in "ab" for i in (1, 2)]
    tree, _ = si.plan(ents, 2)
    day = {"2026-01-05-": {"2026-01-05-a": ["2026-01-05-a1", "2026-01-05-a2"], "2026-01-05-b": ["2026-01-05-b1", "2026-01-05-b2"]}}
    assert tree == {"2026": {"2026-01": {"2026-01-05": day}}}


def test_plan_mixed_dated_undated():
    tree, _ = si.plan(["2026-01-01-a", "2026-01-02-a", "x1", "x2", "y"], 2)
    assert tree == {"2026": ["2026-01-01-a", "2026-01-02-a"], "x": ["x1", "x2"], "y": ["y"]}


def test_plan_codepoint_order():
    tree, _ = si.plan(["b2", "B1", "a1", "b1"], 2)
    assert list(tree) == ["B", "a", "b"] and tree["b"] == ["b1", "b2"]


def test_plan_unsplittable_slug_equals_bucket_key():
    ents = ["ab", "ab-1", "ab-2"]
    tree, bad = si.plan(ents, 2)
    assert tree == {"a": {"ab": ents}} and bad == {"ab"}


def test_plan_unsplittable_dated_slug_equals_day_key():
    ents = ["2026-01-05", "2026-01-05-a", "2026-01-05-b"]
    tree, bad = si.plan(ents, 2)
    assert bad == {"2026-01-05"} and tree["2026"]["2026-01"]["2026-01-05"] == ents


def test_plan_terminates_on_long_shared_prefix():
    ents = ["a" * 60 + str(i) for i in range(5)]
    tree, bad = si.plan(ents, 2)
    assert tree  # terminates, deterministic
    assert si.plan(ents, 2) == (tree, bad)


def test_growth_never_renames_small_buckets():
    base = [f"2026-0{m}-01-x{i}" for m in (1, 2) for i in range(3)] + ["q1", "q2"]
    t0, _ = si.plan(base, 3)
    grown = base + ["2026-01-02-new"]
    t1, _ = si.plan(grown, 3)
    assert t0["2026"]["2026-02"] == t1["2026"]["2026-02"] and t0["q"] == t1["q"]


def test_count():
    tree, _ = si.plan(["a1", "a2", "a3", "b"], 2)
    assert si.count(tree) == 4 and si.count(tree["a"]) == 3 and si.count([]) == 0
