import os

from _lib import intelligence


def put(root, rel):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x\n")


def test_dirs_slug_only_sorted(tmp_path):
    for d in ("b", "a", "Bad_Dir", ".hid", "_x"):
        (tmp_path / d).mkdir()
    (tmp_path / "file.md").write_text("x")
    assert intelligence.dirs(str(tmp_path)) == ["a", "b"]


def test_entities_flat_promoted_exclusions_sort(tmp_path):
    for rel in ("e2.md", "e1.md", ".e1.json", "s.md", "notes.txt", ".hidden.md", "_d.md", "p/p.md", "empty/readme.txt", "e1/e1.md"):
        put(tmp_path, rel)
    ents = intelligence.entities(str(tmp_path), "s")
    assert ents == ["e1", "e2", "p"]
    assert [intelligence.target(e) for e in ents] == ["e1", "e2", "p/p"]
    assert isinstance(ents[2], intelligence.Promoted) and not isinstance(ents[0], intelligence.Promoted)


def test_scan_omits_empty_sources(tmp_path):
    put(tmp_path, "acme/a.md")
    put(tmp_path, "acme/acme.md")
    put(tmp_path, "none/none.md")
    assert intelligence.scan(str(tmp_path)) == {"acme": ["a"]}
