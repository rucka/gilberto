import pytest
from projects_archive_helpers import args


def _src(tmp_path, name="a.pdf", data=b"\x00\xffPDF\r\n"):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def _d(src, name="a.pdf", pillar="projects"):
    return [f"--source={src}", f"--pillar={pillar}", f"--name={name}"]


def test_ac5_copies_bytes_unchanged(archive, pvault, tmp_path):
    src = _src(tmp_path)
    code, out, _ = archive(*_d(src))
    assert code == 0 and out["status"] == "ok" and out["written"] == ["projects/a.pdf"]
    assert (pvault / "projects/a.pdf").read_bytes() == src.read_bytes() and src.exists()
    assert not [p for p in (pvault / "projects").iterdir() if ".tmp." in p.name]


def test_ac5_never_overwrites(archive, pvault, tmp_path, snap):
    (pvault / "projects/a.pdf").write_bytes(b"old")
    before = snap(pvault)
    code, out, _ = archive(*_d(_src(tmp_path)))
    assert code == 1 and out["errors"] == [{"code": "CONFLICT", "path": "projects/a.pdf"}]
    assert snap(pvault) == before


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".", ".."])
def test_ac5_invalid_name(archive, pvault, tmp_path, snap, name):
    before = snap(pvault)
    code, out, _ = archive(*_d(_src(tmp_path), name=name))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH" and snap(pvault) == before


@pytest.mark.parametrize("mk", [lambda t: "relative.pdf", lambda t: str(t / "missing.pdf"), lambda t: str(t)])
def test_ac5_invalid_source(archive, pvault, tmp_path, mk):
    code, out, _ = archive(*_d(mk(tmp_path)))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_ac5_wrong_pillar(archive, pvault, tmp_path):
    code, out, _ = archive(*_d(_src(tmp_path), pillar="intelligence"))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    assert not (pvault / "intelligence/a.pdf").exists()


def test_ac5_write_failure(archive, pvault, tmp_path, snap, monkeypatch):
    import shutil

    before = snap(pvault)
    monkeypatch.setattr(shutil, "copyfile", lambda a, b: (_ for _ in ()).throw(OSError("full")))
    code, out, _ = archive(*_d(_src(tmp_path)))
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and snap(pvault) == before
