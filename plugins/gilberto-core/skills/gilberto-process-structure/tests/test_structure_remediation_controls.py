import json

from st_helpers import CAP, PDF

A, S = f"{CAP}-archive", f"{CAP}-archive-source"


def _only(playbook, root, steps):
    (root / "anatomy/playbooks/structure/intelligence-ingested/core.md").unlink()
    playbook("intelligence-ingested/core.md", steps)


def _apply(run, name="a.pdf"):
    return run("apply", f"--file=intelligence/{name}", "--topic=health", "--entity=a-doc")


def test_r01_control_archive_source_removes_loose_file(root, item, run, playbook):
    _only(playbook, root, [A, S])
    item("a.pdf")
    _, out = _apply(run)
    assert out["status"] == "ok"
    assert (root / "intelligence/health/ingest/_sources/a-doc.pdf").read_bytes() == PDF
    assert not (root / "intelligence/a.pdf").exists()
    assert not (root / "intelligence/a.pdf.ingest.json").exists()


def test_r01_control_done_from_earlier_run_counts(root, item, run, playbook):
    _only(playbook, root, [A, S])
    item("a.pdf")
    chosen = {"topic": "health", "source": "ingest", "entity": "a-doc", "template": "note", "resolved_topic": "health", "done": [A, S]}
    (root / "intelligence/a.pdf.structure.json").write_text(json.dumps(chosen))
    _, out = _apply(run)
    assert out["status"] == "ok"
    assert any("archive-source: skipped (idempotent)" in s for s in out["skipped"])
    assert not (root / "intelligence/a.pdf").exists()
    assert not (root / "intelligence/a.pdf.ingest.json").exists()
    assert not (root / "intelligence/a.pdf.structure.json").exists()


def test_r02_control_real_sidecars_are_not_items(root, item, run):
    item("a.pdf")
    (root / "intelligence/a.pdf.error.md").write_text("# err\n")
    (root / "intelligence/a.pdf.structure.json").write_text("{}\n")
    _, out = run("scan")
    assert [i["file"] for i in out["items"]] == ["intelligence/a.pdf"]
    assert out["ignored"] == []
