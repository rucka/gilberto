import pytest


def test_ac2_folder_defaults(mechanic, vault):
    code, out, _ = mechanic("forge-scope", "--slug=acme", "--layout=folder")
    assert code == 0 and out["status"] == "ok" and out["errors"] == []
    assert "| acme | folder | no | reference |  |" in (vault / "anatomy/scopes.md").read_text()
    for d in ("projects", "intelligence", "journal", "_ingest"):
        assert (vault / "scopes/acme" / d).is_dir()
    assert (vault / "scopes/acme/acme.md").read_text().startswith("---\ntype:")
    assert out["written"][-1] == "anatomy/scopes.md"
    assert not list(vault.rglob("*.tmp.*"))


def test_ac2_tag_options_creates_no_folder(mechanic, vault):
    code, out, _ = mechanic("forge-scope", "--slug=side", "--layout=tag", "--private", "--storage=copy", "--accounts=a@x.io,b")
    assert code == 0 and out["written"] == ["anatomy/scopes.md"]
    assert "| side | tag | yes | copy | a@x.io, b |" in (vault / "anatomy/scopes.md").read_text()
    assert not (vault / "scopes").exists()


def test_registry_rows_accumulate_and_prior_content_stable(mechanic, vault):
    before = (vault / "anatomy/scopes.md").read_text()
    mechanic("forge-scope", "--slug=a", "--layout=tag")
    mechanic("forge-scope", "--slug=b", "--layout=tag")
    assert (vault / "anatomy/scopes.md").read_text() == before + "| a | tag | no | reference |  |\n| b | tag | no | reference |  |\n"


def test_registry_without_table_gets_header(mechanic, vault):
    (vault / "anatomy/scopes.md").write_text("# Scopes\n\nEmpty.\n")
    mechanic("forge-scope", "--slug=a", "--layout=tag")
    assert (vault / "anatomy/scopes.md").read_text().endswith("\n\n| Scope | Layout | Private | Storage mode | Accounts |\n| ----- | ------ | ------- | ------------ | -------- |\n| a | tag | no | reference |  |\n")


@pytest.mark.parametrize(
    "args,code",
    [
        (["--slug=Bad Slug", "--layout=tag"], "INVALID_SLUG"),
        (["--slug=projects", "--layout=tag"], "RESERVED_NAME"),
        (["--slug=journal", "--layout=tag"], "RESERVED_NAME"),
        (["--slug=anatomy", "--layout=tag"], "RESERVED_NAME"),
        (["--slug=scopes", "--layout=folder"], "RESERVED_NAME"),
        (["--slug=ok", "--layout=nested"], "INVALID_LAYOUT"),
        (["--slug=ok", "--layout=tag", "--storage=mirror"], "INVALID_STORAGE"),
        (["--slug=ok", "--layout=tag", "--accounts=a|b"], "INVALID_ACCOUNTS"),
    ],
)
def test_ac3_invalid_writes_nothing(mechanic, vault, tree, args, code):
    before = tree(vault)
    c, out, _ = mechanic("forge-scope", *args)
    assert c == 1 and out["errors"][0]["code"] == code and tree(vault) == before


def test_ac3_exists_writes_nothing(mechanic, vault, tree):
    mechanic("forge-scope", "--slug=acme", "--layout=folder")
    before = tree(vault)
    c, out, _ = mechanic("forge-scope", "--slug=acme", "--layout=tag")
    assert c == 1 and out["errors"][0]["code"] == "SCOPE_EXISTS" and tree(vault) == before


def test_missing_registry(mechanic, vault, tree):
    (vault / "anatomy/scopes.md").unlink()
    before = tree(vault)
    c, out, _ = mechanic("forge-scope", "--slug=a", "--layout=folder")
    assert c == 1 and out["errors"][0]["code"] == "REGISTRY_NOT_FOUND" and tree(vault) == before


def test_ac2_atomic_on_failure(mechanic, vault, tree, monkeypatch):
    import _lib.atomic_write as aw

    real = aw.atomic_write

    def boom(path, data):
        if path.endswith("scopes.md"):
            raise OSError("disk full")
        return real(path, data)

    monkeypatch.setattr(aw, "atomic_write", boom)
    before = tree(vault)
    c, out, _ = mechanic("forge-scope", "--slug=acme", "--layout=folder")
    assert c == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and tree(vault) == before


def test_ac8_requires_root(mechanic, vault):
    import importlib.util, json
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("fs", Path(__file__).resolve().parents[1] / "script.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(["--slug=a", "--layout=tag"], {}) == 1


def test_crlf_registry_keeps_line_endings(mechanic, vault):
    p = vault / "anatomy/scopes.md"
    p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    mechanic("forge-scope", "--slug=a", "--layout=tag")
    assert b"\n" not in p.read_bytes().replace(b"\r\n", b"") and b"| a | tag" in p.read_bytes()



@pytest.mark.parametrize("tail", ["\r\n\r\n", "\r\n", ""])
def test_crlf_registry_single_blank_line_before_table(mechanic, vault, tail):
    p = vault / "anatomy/scopes.md"
    p.write_bytes(("---\r\ntype: anatomy-scopes\r\n---\r\n\r\n# Scopes" + tail).encode())
    mechanic("forge-scope", "--slug=a", "--layout=tag")
    b = p.read_bytes()
    assert b"\n" not in b.replace(b"\r\n", b"")
    assert b"# Scopes\r\n\r\n| " in b and b"\r\n\r\n\r\n" not in b