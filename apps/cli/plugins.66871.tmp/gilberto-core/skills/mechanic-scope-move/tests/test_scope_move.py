import pytest

FM = '---\ntype: "projects-index"\ntopics: []\ncreated: "2020-01-01"\nupdated: "2020-01-01"\n%s---\n\n%s'


def note(body="", scope=None):
    return FM % (f'scope: "{scope}"\n' if scope else "", body)


def put(vault, rel, text):
    p = vault / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def scope_row(vault, layout, slug="acme"):
    p = vault / "anatomy/scopes.md"
    p.write_text(p.read_text() + f"| {slug} | {layout} | no | reference |  |\n")


@pytest.fixture
def tagged(vault):
    scope_row(vault, "tag")
    put(vault, "projects/x/x.md", note("see [[projects/x/x]] [[x]] [[projects/other/other|o]] [[projects/x/x#h]] [[projects/x/x.md]]\n", "acme"))
    put(vault, "projects/x/.x.json", "{}")
    put(vault, "projects/other/other.md", note("link [[projects/x/x|alias]] ![[projects/x/x]] [[other]]\n"))
    put(vault, "intelligence/t/s/a.md", note("a\n", "acme"))
    put(vault, "journal/j.md", note("j\n", "acme"))
    put(vault, "journal/k.md", note("keep\n", "elsewhere"))
    return vault


def test_ac4_tag_to_folder(mechanic, tagged):
    code, out, _ = mechanic("scope-move", "--slug=acme", "--to=folder")
    assert code == 0 and out["status"] == "ok"
    s = tagged / "scopes/acme"
    assert (s / "projects/x/x.md").is_file() and (s / "projects/x/.x.json").is_file()
    assert (s / "intelligence/t/s/a.md").is_file() and (s / "journal/j.md").is_file()
    assert (s / "acme.md").is_file() and (s / "_ingest").is_dir()
    assert not (tagged / "projects/x").exists() and not (tagged / "intelligence/t").exists() and not (tagged / "journal/j.md").exists()
    assert (tagged / "journal/k.md").is_file() and (tagged / "projects/other/other.md").is_file()
    assert "| acme | folder | no | reference |  |" in (tagged / "anatomy/scopes.md").read_text()
    assert out["written"][-1] == "anatomy/scopes.md"


def test_ac5_path_wikilinks_rewritten_basename_untouched(mechanic, tagged):
    mechanic("scope-move", "--slug=acme", "--to=folder")
    assert (tagged / "projects/other/other.md").read_text() == note("link [[scopes/acme/projects/x/x|alias]] ![[scopes/acme/projects/x/x]] [[other]]\n")
    moved = (tagged / "scopes/acme/projects/x/x.md").read_text()
    assert "[[scopes/acme/projects/x/x]] [[x]] [[projects/other/other|o]] [[scopes/acme/projects/x/x#h]] [[scopes/acme/projects/x/x.md]]" in moved


def test_ac4_folder_to_tag_roundtrip(mechanic, tagged):
    mechanic("scope-move", "--slug=acme", "--to=folder")
    code, out, _ = mechanic("scope-move", "--slug=acme", "--to=tag")
    assert code == 0 and out["status"] == "ok"
    x = (tagged / "projects/x/x.md").read_text()
    assert x.count('scope: "acme"') == 1 and "[[projects/x/x]]" in x and (tagged / "projects/x/.x.json").is_file()
    assert (tagged / "intelligence/t/s/a.md").is_file()
    assert (tagged / "projects/other/other.md").read_text() == note("link [[projects/x/x|alias]] ![[projects/x/x]] [[other]]\n")
    assert "| acme | tag |" in (tagged / "anatomy/scopes.md").read_text()
    assert not (tagged / "scopes/acme/projects/x").exists() and (tagged / "scopes/acme/projects").is_dir()


def test_folder_to_tag_adds_scope_to_unscoped_file(mechanic, vault):
    scope_row(vault, "folder")
    put(vault, "scopes/acme/projects/y/y.md", note("y\n"))
    put(vault, "scopes/acme/projects/y/img.png", "bin")
    code, _, _ = mechanic("scope-move", "--slug=acme", "--to=tag")
    assert code == 0
    assert (vault / "projects/y/y.md").read_text() == FM % ('scope: "acme"\n', "y\n")
    assert (vault / "projects/y/img.png").read_text() == "bin"


def test_ac6_unchanged_noop(mechanic, tagged, tree):
    before = tree(tagged)
    code, out, _ = mechanic("scope-move", "--slug=acme", "--to=tag")
    assert code == 0 and out["status"] == "unchanged" and out["written"] == [] and tree(tagged) == before


def test_ac5_conflict_moves_nothing(mechanic, tagged, tree):
    put(tagged, "scopes/acme/journal/j.md", "existing")
    before = tree(tagged)
    code, out, _ = mechanic("scope-move", "--slug=acme", "--to=folder")
    assert code == 1 and out["errors"][0]["code"] == "MOVE_CONFLICT"
    assert out["errors"][0]["conflicts"] == ["scopes/acme/journal/j.md"] and tree(tagged) == before


def test_ac5_folder_to_tag_conflict(mechanic, vault, tree):
    scope_row(vault, "folder")
    put(vault, "scopes/acme/projects/y/y.md", note("y\n"))
    put(vault, "projects/y/y.md", "root")
    before = tree(vault)
    code, out, _ = mechanic("scope-move", "--slug=acme", "--to=tag")
    assert code == 1 and out["errors"][0]["code"] == "MOVE_CONFLICT" and tree(vault) == before


def test_ac5_rollback_on_error(mechanic, tagged, tree, monkeypatch):
    import _lib.atomic_write as aw

    real = aw.atomic_write

    def boom(path, data):
        if path.endswith("other.md") or path.endswith("scopes.md"):
            raise OSError("disk full")
        return real(path, data)

    monkeypatch.setattr(aw, "atomic_write", boom)
    before = tree(tagged)
    code, out, _ = mechanic("scope-move", "--slug=acme", "--to=folder")
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and out["errors"][0]["rolledBack"] is True
    monkeypatch.undo()
    assert tree(tagged) == before


def test_ac3_errors(mechanic, tagged, tree):
    before = tree(tagged)
    for args, code in ((["--slug=nope", "--to=folder"], "SCOPE_NOT_FOUND"), (["--slug=acme", "--to=bad"], "INVALID_LAYOUT")):
        c, out, _ = mechanic("scope-move", *args)
        assert c == 1 and out["errors"][0]["code"] == code
    assert tree(tagged) == before


def test_list_scope_value_only_exact_match_moves(mechanic, vault):
    scope_row(vault, "tag")
    put(vault, "projects/m/m.md", FM % ('scope: ["acme", "other"]\n', "m\n"))
    put(vault, "projects/n/n.md", FM % ('scope: ["acme"]\n', "n\n"))
    mechanic("scope-move", "--slug=acme", "--to=folder")
    assert (vault / "projects/m/m.md").is_file() and (vault / "scopes/acme/projects/n/n.md").is_file()


def test_crlf_preserved(mechanic, vault):
    scope_row(vault, "tag")
    p = vault / "projects/c"
    p.mkdir()
    (p / "c.md").write_bytes(b'---\r\ntype: "projects-index"\r\nscope: "acme"\r\n---\r\nline [[projects/c/c]]\r\n')
    mechanic("scope-move", "--slug=acme", "--to=folder")
    assert (vault / "scopes/acme/projects/c/c.md").read_bytes() == b'---\r\ntype: "projects-index"\r\nscope: "acme"\r\n---\r\nline [[scopes/acme/projects/c/c]]\r\n'


def test_folder_to_tag_attachment_embeds_rewritten(mechanic, vault):
    scope_row(vault, "folder")
    put(vault, "scopes/acme/projects/y/y.md", note("![[scopes/acme/projects/y/img.png]]\n"))
    put(vault, "scopes/acme/projects/y/img.png", "bin")
    put(vault, "journal/n.md", note("![[scopes/acme/projects/y/img.png]]\n"))
    mechanic("scope-move", "--slug=acme", "--to=tag")
    assert "![[projects/y/img.png]]" in (vault / "projects/y/y.md").read_text()
    assert (vault / "journal/n.md").read_text() == note("![[projects/y/img.png]]\n")


def test_table_escaped_alias_rewritten(mechanic, tagged):
    put(tagged, "journal/t.md", "| a | [[projects/x/x\\|X]] |\n")
    mechanic("scope-move", "--slug=acme", "--to=folder")
    assert (tagged / "journal/t.md").read_text() == "| a | [[scopes/acme/projects/x/x\\|X]] |\n"


def test_crlf_registry_keeps_line_endings(mechanic, tagged):
    p = tagged / "anatomy/scopes.md"
    p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    mechanic("scope-move", "--slug=acme", "--to=folder")
    assert b"\n" not in p.read_bytes().replace(b"\r\n", b"")
