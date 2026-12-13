from st_helpers import CAP, structure

A, S, R = f"{CAP}-archive", f"{CAP}-archive-source", f"{CAP}-refresh-index"


def steps(run):
    _, out = run("scan")
    return out["items"][0]["steps"] if out["items"] else out


def test_ac4_core_then_contributors_in_filename_order_dupes_dropped(item, run, playbook, root):
    (root / "anatomy/playbooks/structure/intelligence-ingested/core.md").unlink()
    playbook("intelligence-ingested/core.md", [A, S])
    playbook("intelligence-ingested/zeta.md", [R, A])
    playbook("intelligence-ingested/alpha.md", [R])
    item("a.pdf")
    assert steps(run) == [A, S, R]


def test_ac4_flat_core_file(item, run, playbook, root):
    (root / "anatomy/playbooks/structure/intelligence-ingested/core.md").unlink()
    playbook("intelligence-ingested.md", [A, S, R])
    item("a.pdf")
    assert steps(run) == [A, S, R]


def test_ac4_flat_core_and_dir_contributor(item, run, playbook, root):
    (root / "anatomy/playbooks/structure/intelligence-ingested/core.md").unlink()
    playbook("intelligence-ingested.md", [A])
    playbook("intelligence-ingested/plugin.md", [S, A])
    item("a.pdf")
    assert steps(run) == [A, S]


def test_ac5_pillar_without_playbook_untouched(root, item, run, tree_of):
    item("x.pdf", pillar="pulse")
    before = tree_of(root)
    _, out = run("scan")
    assert out["items"] == [] and out["noPlaybook"] == ["pulse/x.pdf"]
    code, out = run("apply", "--file=pulse/x.pdf", "--topic=health", "--entity=x")
    assert (code, out["status"], out["skipped"]) == (0, "skipped", ["pulse/x.pdf: NO_PLAYBOOK"])
    assert tree_of(root) == before


def test_invalid_playbook_dispatches_nothing(root, item, run, playbook, tree_of):
    playbook("intelligence-ingested/bad.md", [], raw="no frontmatter here\n")
    item("a.pdf")
    before = tree_of(root)
    _, out = run("scan")
    assert out["items"] == [] and out["invalid"][0]["code"] == "INVALID_PLAYBOOK" and out["invalid"][0]["pillar"] == "intelligence"
    code, out = run("apply", "--file=intelligence/a.pdf", "--topic=health", "--entity=a")
    assert (code, out["status"], out["errors"][0]["code"]) == (0, "error", "INVALID_PLAYBOOK")
    assert tree_of(root) == before


def test_foreign_skill_in_dispatch_is_invalid_playbook(item, run, playbook, root):
    playbook("intelligence-ingested/evil.md", ["rm-rf", A])
    item("a.pdf")
    assert run("scan")[1]["invalid"][0]["code"] == "INVALID_PLAYBOOK"


def test_unsupported_step_keeps_item_and_writes_error(root, item, run, playbook):
    playbook("intelligence-ingested/x.md", [f"{CAP}-frobnicate"])
    item("a.pdf")
    _, out = run("apply", "--file=intelligence/a.pdf", "--topic=health", "--entity=a")
    assert out["status"] == "error" and out["errors"][0]["code"] == "UNSUPPORTED_STEP"
    assert (root / "intelligence/a.pdf").is_file()
    assert "UNSUPPORTED_STEP" in (root / "intelligence/a.pdf.error.md").read_text()
    assert not (root / "intelligence/health").exists()


def test_missing_capability_keeps_item(root, item, run, env, tmp_path):
    (tmp_path / "empty").mkdir()
    item("a.pdf")
    _, out = run("apply", "--file=intelligence/a.pdf", "--topic=health", "--entity=a", env={**env, "GILBERTO_SKILLS_DIR": str(tmp_path / "empty")})
    assert out["errors"][0]["code"] == "STEP_MISSING"
    assert (root / "intelligence/a.pdf").is_file() and (root / "intelligence/a.pdf.error.md").is_file()
    assert not (root / "intelligence/health").exists()


def test_orphans_ignored_and_reported(root, item, run):
    item("lonely.pdf", sidecar=False)
    (root / "intelligence/gone.pdf.ingest.json").write_text("{}\n")
    _, out = run("scan")
    assert out["items"] == []
    assert sorted((i["file"], i["reason"]) for i in out["ignored"]) == [
        ("intelligence/gone.pdf", "ORPHAN_SIDECAR"),
        ("intelligence/lonely.pdf", "NO_SIDECAR"),
    ]


def test_folder_note_is_not_reported(run):
    assert run("scan")[1]["ignored"] == []


def test_locked_run_is_skipped(root, item, run):
    import fcntl

    item("a.pdf")
    with open(root / "_ingest/.structure.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _, out = run("apply", "--file=intelligence/a.pdf", "--topic=health", "--entity=a")
        assert (out["status"], out["skipped"]) == ("skipped", ["intelligence/a.pdf: locked"])
        (root / "_ingest/.structure.refresh").write_text('["x"]\n')
        assert run("finish")[1]["status"] == "skipped"
    assert (root / "intelligence/a.pdf").is_file()


def test_invalid_args_exit_1(item, run, root):
    item("a.pdf")
    for argv in (
        ["apply", "--file=intelligence/a.pdf", "--topic=health"],  # entity missing
        ["apply", "--file=intelligence/a.pdf", "--topic=Bad Topic", "--entity=a"],
        ["apply", "--file=../x", "--topic=health", "--entity=a"],
        ["apply", "--file=intelligence/a.pdf", "--topic=health", "--entity=a/b"],
        ["apply", "--file=nowhere/a.pdf", "--topic=health", "--entity=a"],
    ):
        code, out = run(*argv)
        assert code == 1 and out["status"] == "error", argv
    code, out = run("apply", "--file=intelligence/nope.pdf", "--topic=health", "--entity=a")
    assert (code, out["errors"][0]["code"]) == (1, "NOT_FOUND")
    assert (root / "intelligence/a.pdf").is_file()


def test_ingest_hook_documented():
    skills = structure.__file__.rsplit("/", 2)[0]
    text = open(f"{skills}/gilberto-process-ingest/SKILL.md").read()
    assert "gilberto-process-structure" in text and "archived" in text
