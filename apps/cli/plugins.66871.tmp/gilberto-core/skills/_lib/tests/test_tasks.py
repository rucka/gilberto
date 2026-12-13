import os

from _lib import tasks


def test_creates_file_with_header(tmp_path):
    (tmp_path / "journey").mkdir()
    assert tasks.append_task(str(tmp_path), "- [ ] a") is True
    text = (tmp_path / "journey/tasks.md").read_text()
    assert text.startswith("---\ntype: tasks\n") and text.endswith("# Tasks\n- [ ] a\n")


def test_creates_missing_dir(tmp_path):
    assert tasks.append_task(str(tmp_path), "- [ ] a") is True
    assert (tmp_path / "journey/tasks.md").is_file()


def test_appends_to_existing(tmp_path):
    (tmp_path / "journey").mkdir()
    (tmp_path / "journey/tasks.md").write_text("---\ntype: tasks\n---\n\n- [ ] x\n")
    assert tasks.append_task(str(tmp_path), "- [ ] y") is True
    assert (tmp_path / "journey/tasks.md").read_text().endswith("- [ ] x\n- [ ] y\n")


def test_dedupe_leaves_file_untouched(tmp_path):
    (tmp_path / "journey").mkdir()
    p = tmp_path / "journey/tasks.md"
    p.write_text("- [ ] x\n")
    before = os.stat(p).st_mtime_ns
    assert tasks.append_task(str(tmp_path), "- [ ] x") is False
    assert p.read_text() == "- [ ] x\n" and os.stat(p).st_mtime_ns == before
