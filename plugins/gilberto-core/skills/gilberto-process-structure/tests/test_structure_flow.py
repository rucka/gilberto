import hashlib
import json

from st_helpers import CAP, PDF

ARCHIVE, SOURCE, REFRESH = f"{CAP}-archive", f"{CAP}-archive-source", f"{CAP}-refresh-index"


def apply(run, name="a.pdf", **over):
    a = {"topic": "health", "source": "ingest", "entity": "a-doc", **over}
    return run("apply", f"--file=intelligence/{name}", *[f"--{k}={v}" for k, v in a.items() if v is not None])


def test_ac1_archive_then_original_then_cleanup(root, item, run):
    item("a.pdf")
    code, out = apply(run)
    assert (code, out["status"]) == (0, "ok")
    assert out["errors"] == []
    entity = root / "intelligence/health/ingest/a-doc.md"
    assert entity.is_file()
    assert (root / "intelligence/health/ingest/_sources/a-doc.pdf").read_bytes() == PDF
    assert 'original: "[[intelligence/health/ingest/_sources/a-doc.pdf]]"' in entity.read_text()
    assert not (root / "intelligence/a.pdf").exists()
    assert not (root / "intelligence/a.pdf.ingest.json").exists()
    assert not (root / "intelligence/a.pdf.structure.json").exists()


def test_ac2_refresh_once_per_run_at_finish(root, item, run):
    item("a.pdf"), item("b.pdf")
    apply(run, "a.pdf", entity="e-a")
    apply(run, "b.pdf", entity="e-b")
    assert "e-a" not in (root / "intelligence/intelligence.md").read_text()
    code, out = run("finish")
    assert (code, out["status"]) == (0, "ok")
    assert "intelligence/health/health" in (root / "intelligence/intelligence.md").read_text()
    topic = (root / "intelligence/health/health.md").read_text()
    assert "[[intelligence/health/ingest/e-a|e-a]]" in topic and "[[intelligence/health/ingest/e-b|e-b]]" in topic


def test_refresh_dispatched_once_even_for_many_items(item, run, env, tmp_path):
    skills = tmp_path / "stubs" / "p" / "skills"
    log = tmp_path / "calls.log"
    body = "import os, sys\nopen(os.environ['CALLS'], 'a').write(os.path.basename(os.path.dirname(os.path.abspath(__file__))) + '\\n')\n"
    land = "a = dict(x.lstrip('-').split('=', 1) for x in sys.argv[1:])\nprint('{\"status\":\"ok\",\"written\":[\"intelligence/%s/%s/%s.md\"],\"skipped\":[],\"errors\":[]}' % (a['topic'], a['source'], a['entity']))\n"
    ok = "print('{\"status\":\"ok\",\"written\":[],\"skipped\":[],\"errors\":[]}')\n"
    for n, tail in ((ARCHIVE, land), (SOURCE, ok), (REFRESH, ok)):
        (skills / n).mkdir(parents=True)
        (skills / n / "script.py").write_text(body + tail)
    e = {**env, "GILBERTO_SKILLS_DIR": str(tmp_path / "stubs"), "CALLS": str(log)}
    for n in ("a.pdf", "b.pdf", "c.pdf"):
        item(n)
        assert run("apply", f"--file=intelligence/{n}", "--topic=health", f"--entity=e-{n[0]}", env=e)[1]["status"] == "ok"
    assert run("finish", env=e)[1]["status"] == "ok"
    assert log.read_text().split().count(REFRESH) == 1
    assert log.read_text().split().count(ARCHIVE) == 3


def test_ac3_unknown_topic_goes_uncategorized(root, item, run):
    item("a.pdf")
    code, out = apply(run, topic="not-registered")
    assert out["status"] == "ok"
    assert (root / "intelligence/_uncategorized/ingest/a-doc.md").is_file()
    assert (root / "intelligence/_uncategorized/ingest/_sources/a-doc.pdf").read_bytes() == PDF
    assert not (root / "intelligence/a.pdf").exists()


def test_unknown_source_falls_back_to_ingest(root, item, run):
    item("a.pdf")
    _, out = apply(run, source="never-registered")
    assert out["status"] == "ok"
    assert (root / "intelligence/health/ingest/a-doc.md").is_file()


def test_known_source_is_used(root, item, run):
    (root / "anatomy/playbooks/intelligence/sources/acme.md").write_text("---\ntype: anatomy-sources\n---\n")
    item("a.pdf")
    apply(run, source="acme")
    assert (root / "intelligence/health/acme/a-doc.md").is_file()


def test_ac6_failure_keeps_loose_and_reuses_chosen_args(root, item, run):
    item("a.pdf")
    clash = root / "intelligence/health/ingest/_sources/a-doc.pdf"
    clash.parent.mkdir(parents=True)
    clash.write_bytes(b"other bytes")
    _, out = apply(run)
    assert out["status"] == "error"
    assert out["errors"][0]["code"] == "CONFLICT"
    assert (root / "intelligence/a.pdf").read_bytes() == PDF
    assert (root / "intelligence/a.pdf.ingest.json").is_file()
    assert "CONFLICT" in (root / "intelligence/a.pdf.error.md").read_text()
    chosen = json.loads((root / "intelligence/a.pdf.structure.json").read_text())
    assert (chosen["topic"], chosen["source"], chosen["entity"], chosen["template"]) == ("health", "ingest", "a-doc", "note")

    clash.unlink()
    _, out = apply(run, entity="different")  # chosen args win: no duplicate entity
    assert out["status"] == "ok"
    assert any("archive (idempotent)" in s or ARCHIVE in s for s in out["skipped"])
    assert not (root / "intelligence/health/ingest/different.md").exists()
    assert (root / "intelligence/health/ingest/a-doc.md").is_file()
    assert not (root / "intelligence/a.pdf.error.md").exists()
    assert not (root / "intelligence/a.pdf").exists()


def test_ac6_scan_lists_failed_item_with_chosen_args(root, item, run):
    item("a.pdf")
    clash = root / "intelligence/health/ingest/_sources/a-doc.pdf"
    clash.parent.mkdir(parents=True)
    clash.write_bytes(b"x")
    apply(run)
    _, out = run("scan")
    (it,) = out["items"]
    assert it["file"] == "intelligence/a.pdf" and it["chosen"]["entity"] == "a-doc"


def test_ac7_nothing_pending_writes_nothing(root, run, tree_of):
    before = tree_of(root)
    for cmd in ("scan", "finish"):
        code, out = run(cmd)
        assert code == 0 and out["status"] == "ok"
    assert tree_of(root) == before
    assert run("scan")[1]["items"] == []


def test_rerun_after_success_writes_nothing(root, item, run, tree_of):
    item("a.pdf")
    apply(run)
    run("finish")
    before = tree_of(root)
    run("scan"), run("finish")
    assert tree_of(root) == before


def test_refresh_error_keeps_marker_and_retries(root, item, run):
    item("a.pdf")
    apply(run)
    (root / "intelligence/intelligence.md").write_text("<!-- gilberto:index -->\n")  # unpaired marker => INVALID_INDEX
    _, out = run("finish")
    assert out["status"] == "error" and out["errors"][0]["code"] == "INVALID_INDEX"
    assert (root / "intelligence/health/ingest/a-doc.md").is_file()
    assert run("scan")[1]["refreshPending"] is True
    (root / "intelligence/intelligence.md").write_text("---\ntype: intelligence-index\ntopics: []\n---\n\n# intelligence\n")
    assert run("finish")[1]["status"] == "ok"
    assert run("scan")[1]["refreshPending"] is False


def test_sha_of_original_matches(root, item, run):
    item("a.pdf")
    apply(run)
    got = (root / "intelligence/health/ingest/_sources/a-doc.pdf").read_bytes()
    assert hashlib.sha256(got).digest() == hashlib.sha256(PDF).digest()
