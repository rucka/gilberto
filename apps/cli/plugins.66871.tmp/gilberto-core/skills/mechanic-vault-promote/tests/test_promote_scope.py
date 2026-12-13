import pytest

NOTE = '---\ntype: "projects-index"\ntopics: []\ncreated: "2020-01-01"\nupdated: "2020-01-01"\n---\n\nbody\n'


@pytest.fixture
def scoped(vault):
    (vault / "anatomy/scopes.md").write_text((vault / "anatomy/scopes.md").read_text() + "| acme | folder | no | reference |  |\n")
    (vault / "scopes/acme/projects").mkdir(parents=True)
    return vault


def test_ac7_promote_in_scope(mechanic, scoped):
    (scoped / "scopes/acme/projects/alpha.md").write_text(NOTE)
    code, out, _ = mechanic("promote", "--path=scopes/acme/projects/alpha.md")
    assert code == 0 and out["written"] == ["scopes/acme/projects/alpha", "scopes/acme/projects/alpha/alpha.md"]
    assert not (scoped / "scopes/acme/projects/alpha.md").exists()
    assert "body" in (scoped / "scopes/acme/projects/alpha/alpha.md").read_text()


def test_ac7_collapse_in_scope(mechanic, scoped):
    d = scoped / "scopes/acme/projects/alpha"
    d.mkdir()
    (d / "alpha.md").write_text(NOTE)
    code, out, _ = mechanic("collapse", "--path=scopes/acme/projects/alpha")
    assert code == 0 and out["written"] == ["scopes/acme/projects/alpha.md"] and not d.exists()


@pytest.mark.parametrize(
    "op,path,code",
    [
        ("promote", "scopes/ghost/projects/alpha.md", "SCOPE_NOT_FOUND"),
        ("collapse", "scopes/ghost/projects/alpha", "SCOPE_NOT_FOUND"),
        ("promote", "scopes/acme/me/alpha.md", "PILLAR_NOT_FOUND"),
        ("promote", "scopes/acme/journal/alpha.md", "PILLAR_NOT_FOUND"),
        ("promote", "scopes/acme/projects.md", "INVALID_SLUG"),
    ],
)
def test_ac7_scope_must_exist_and_path_valid(mechanic, scoped, op, path, code):
    c, out, _ = mechanic(op, f"--path={path}")
    assert c == 1 and out["errors"][0]["code"] == code


def test_ac8_root_paths_unaffected_without_registry(mechanic, vault):
    (vault / "anatomy/scopes.md").unlink()
    (vault / "projects/alpha.md").write_text(NOTE)
    code, _, _ = mechanic("promote", "--path=projects/alpha.md")
    assert code == 0
