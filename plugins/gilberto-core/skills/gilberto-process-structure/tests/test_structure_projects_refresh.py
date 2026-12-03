from st_helpers import PDF

REFRESH = "gilberto-capability-projects-refresh-index"


def test_ac5_projects_refresh_index_accepted_and_run_once_at_finish(root, item, run, playbook):
    playbook("projects-ingested/core.md", [REFRESH])
    (root / "projects/editorial").mkdir()
    (root / "projects/editorial/m1.md").write_text("x\n")
    item("a.pdf", pillar="projects", data=PDF)
    code, out = run("apply", "--file=projects/a.pdf", "--topic=x", "--entity=x")
    assert (code, out["status"], out["errors"]) == (0, "ok", [])
    assert "m1" not in (root / "projects/projects.md").read_text() and not (root / "projects/editorial/editorial.md").exists()
    code, out = run("finish")
    assert (code, out["status"], out["errors"]) == (0, "ok", [])
    assert "projects/projects.md" in out["written"] and "projects/editorial/editorial.md" in out["written"]
    assert "[[projects/editorial/editorial|editorial]] (1)" in (root / "projects/projects.md").read_text()
