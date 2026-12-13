import hashlib
import os

import pytest

import as_helpers
from as_helpers import PDF, args, original, put, tree

E1 = "intelligence/health/acme/e1.md"


def err(out):
    return out["errors"][0]["code"]


@pytest.fixture
def pdf(asvault):
    return put(asvault, "_ingest/Doc.PDF", PDF)


def test_copy_and_link(asource, asvault, pdf):
    code, out, _ = asource(*args(file=str(pdf)))
    dest = asvault / "intelligence/health/acme/_sources/e1.pdf"
    assert code == 0 and out["written"] == ["intelligence/health/acme/_sources/e1.pdf", E1]
    assert dest.read_bytes() == PDF and hashlib.sha256(dest.read_bytes()).digest() == hashlib.sha256(PDF).digest()
    assert original(asvault / E1) == "[[intelligence/health/acme/_sources/e1.pdf]]"
    assert pdf.read_bytes() == PDF  # copy, never move


@pytest.mark.parametrize("name,data", [("a.html", b"<html>\r\n\xff</html>"), ("a.md", b"# t\n"), ("a.bin", b"\x00\x01")])
def test_binary_safe(asource, asvault, name, data):
    f = put(asvault, f"_ingest/{name}", data)
    assert asource(*args(file=str(f)))[0] == 0
    ext = name.split(".")[1]
    assert (asvault / f"intelligence/health/acme/_sources/e1.{ext}").read_bytes() == data


def test_promoted_and_uncategorized(asource, asvault, pdf):
    assert asource(*args(entity="p", file=str(pdf)))[0] == 0
    assert (asvault / "intelligence/health/acme/_sources/p.pdf").read_bytes() == PDF
    assert original(asvault / "intelligence/health/acme/p/p.md") == "[[intelligence/health/acme/_sources/p.pdf]]"
    assert not (asvault / "intelligence/health/acme/p/_sources").exists()
    assert asource(*args(topic="_uncategorized", entity="u", file=str(pdf)))[0] == 0
    assert (asvault / "intelligence/_uncategorized/acme/_sources/u.pdf").read_bytes() == PDF


def test_rerun_idempotent(asource, asvault, pdf):
    asource(*args(file=str(pdf)))
    before = tree(asvault)
    code, out, err_ = asource(*args(file=str(pdf)))
    assert code == 0 and out["status"] == "skipped" and not out["written"] and "skipped (idempotent)" in err_
    assert tree(asvault) == before


def test_dest_different_bytes_conflicts(asource, asvault, pdf):
    put(asvault, "intelligence/health/acme/_sources/e1.pdf", b"other")
    before = tree(asvault)
    code, out, _ = asource(*args(file=str(pdf)))
    assert code == 1 and err(out) == "CONFLICT" and tree(asvault) == before


def test_original_differs_conflicts(asource, asvault, pdf):
    asource(*args(ref="https://example.com"))
    before = tree(asvault)
    code, out, _ = asource(*args(file=str(pdf)))
    assert code == 1 and err(out) == "CONFLICT" and tree(asvault) == before


def test_same_dest_no_link_links_only(asource, asvault, pdf):
    put(asvault, "intelligence/health/acme/_sources/e1.pdf", PDF)
    code, out, _ = asource(*args(file=str(pdf)))
    assert code == 0 and out["written"] == [E1]


def test_outside_vault(asource, asvault, tmp_path):
    f = tmp_path / "out.pdf"
    f.write_bytes(PDF)
    before = tree(asvault)
    code, out, _ = asource(*args(file=str(f)))
    assert code == 1 and err(out) == "INVALID_PATH" and tree(asvault) == before


def test_symlink_escape(asource, asvault, tmp_path):
    f = tmp_path / "out.pdf"
    f.write_bytes(PDF)
    (asvault / "_ingest").mkdir()
    os.symlink(f, asvault / "_ingest/link.pdf")
    code, out, _ = asource(*args(file=str(asvault / "_ingest/link.pdf")))
    assert code == 1 and err(out) == "INVALID_PATH" and not (asvault / "intelligence/health/acme/_sources").exists()


def test_missing_directory_relative(asource, asvault):
    (asvault / "_ingest/d.pdf").mkdir(parents=True)
    for f in (str(asvault / "_ingest/nope.pdf"), str(asvault / "_ingest/d.pdf"), "rel/x.pdf"):
        code, out, _ = asource(*args(file=f))
        assert code == 1 and err(out) == "INVALID_PATH", f


@pytest.mark.parametrize("name", ["noext", "x.", "x.toolongextension1", "x.p-f"])
def test_bad_extension(asource, asvault, name):
    f = put(asvault, f"_ingest/{name}", b"x")
    code, out, _ = asource(*args(file=str(f)))
    assert code == 1 and err(out) == "INVALID_ARGS"


def test_rollback_on_entity_write_failure(asource, asvault, pdf, monkeypatch):
    import _lib.atomic_write as aw

    def boom(path, data):
        raise OSError("disk full")

    monkeypatch.setattr(aw, "atomic_write", boom)
    before = tree(asvault)
    code, out, _ = asource(*args(file=str(pdf)))
    assert code == 1 and err(out) == "WRITE_FAILED" and tree(asvault) == before
    assert pdf.read_bytes() == PDF
