import pytest

from _lib import scopes
from _lib.result import MechanicError


def reg(vault, *rows):
    p = vault / "anatomy/scopes.md"
    p.write_text(p.read_text() + "".join(r + "\n" for r in rows))


@pytest.fixture
def root(vault):
    return str(vault.resolve())


@pytest.mark.parametrize("pillar", ["projects", "intelligence", "journal", "_ingest"])
def test_ac1_no_scope_is_root_pillar(root, pillar):
    assert scopes.resolve(root, pillar) == f"{root}/{pillar}"


@pytest.mark.parametrize("pillar", ["projects", "intelligence", "journal", "_ingest"])
def test_ac1_folder_scope(vault, root, pillar):
    reg(vault, "| acme | folder | no | reference | |")
    assert scopes.resolve(root, pillar, "acme") == f"{root}/scopes/acme/{pillar}"


def test_ac1_tag_scope_is_root_pillar(vault, root):
    reg(vault, "| side | tag | no | reference | |")
    assert scopes.resolve(root, "projects", "side") == f"{root}/projects"


def test_ac1_unknown_scope(root):
    with pytest.raises(MechanicError) as e:
        scopes.resolve(root, "projects", "nope")
    assert e.value.code == "SCOPE_NOT_FOUND"


def test_ac1_unknown_pillar(root):
    with pytest.raises(MechanicError) as e:
        scopes.resolve(root, "me")
    assert e.value.code == "INVALID_PILLAR"


def test_ac1_stays_inside_root(vault, root):
    reg(vault, "| acme | folder | no | reference | |")
    (vault / "scopes").mkdir()
    (vault / "scopes/acme").symlink_to("/tmp")
    with pytest.raises(MechanicError) as e:
        scopes.resolve(root, "projects", "acme")
    assert e.value.code == "INVALID_PATH"


def test_ac8_no_registry_is_root_only(vault, root):
    (vault / "anatomy/scopes.md").unlink()
    assert scopes.registry(root) == []
    assert scopes.resolve(root, "journal") == f"{root}/journal"


def test_parse_row_fields(vault, root):
    reg(vault, "| acme | folder | yes | copy | a@x.io, b |")
    assert scopes.registry(root) == [{"scope": "acme", "layout": "folder", "private": "yes", "storage": "copy", "accounts": ["a@x.io", "b"]}]
