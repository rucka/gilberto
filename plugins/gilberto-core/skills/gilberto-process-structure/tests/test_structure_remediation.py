from st_helpers import CAP, PDF

A, R = f"{CAP}-archive", f"{CAP}-refresh-index"


def _only(playbook, root, steps):
    (root / "anatomy/playbooks/structure/intelligence-ingested/core.md").unlink()
    playbook("intelligence-ingested/core.md", steps)


def _apply(run, name="a.pdf"):
    return run("apply", f"--file=intelligence/{name}", "--topic=health", "--entity=a-doc")


def test_r01_no_archive_source_keeps_loose_file(root, item, run, playbook):
    _only(playbook, root, [A, R])
    item("a.pdf")
    _apply(run)
    assert (root / "intelligence/a.pdf").read_bytes() == PDF
    assert (root / "intelligence/a.pdf.ingest.json").is_file()


def test_r01_refresh_only_keeps_loose_file(root, item, run, playbook):
    _only(playbook, root, [R])
    item("a.pdf")
    _apply(run)
    assert (root / "intelligence/a.pdf").read_bytes() == PDF
    assert (root / "intelligence/a.pdf.ingest.json").is_file()


def test_r02_ingested_error_md_name_is_pending(root, item, run):
    item("build.error.md", data=b"# build\n")
    _, out = run("scan")
    assert [i["file"] for i in out["items"]] == ["intelligence/build.error.md"]


def test_r02_ingested_structure_json_name_is_pending(root, item, run):
    item("notes.structure.json", data=b"{}\n")
    _, out = run("scan")
    assert [i["file"] for i in out["items"]] == ["intelligence/notes.structure.json"]
