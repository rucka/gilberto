import json
import runpy
from pathlib import Path

import pytest

from _lib import scopes
from fetch_helpers import block

URL = "https://wiki.example/page"
READER = "utility-wiki-read"
ITEM = {"id": "page", "markdown": "---\ntype: reference\n---\nSummary\n"}


@pytest.fixture
def capture(fetch, source, utility):
    source("intelligence", "core", block(URL, provider="wiki"))
    utility(READER, [ITEM])
    (Path(utility.path) / READER / "SKILL.md").write_text('---\nmetadata: {"scoped-markdown": "true"}\n---\n')
    anatomy = fetch.root / "anatomy"
    profiles = anatomy / "integrations/wiki"
    profiles.mkdir(parents=True)

    def configure(profile="team", scope="work", layout="tag", storage="reference", account=None, registered=None):
        (anatomy / "preferences.md").write_text(f"## Integrations\nwiki: {profile}\n")
        (profiles / f"{profile}.md").write_text(f"---\ntype: integration\nscope: {scope}\n---\n")
        row = scopes.row(registered or scope, layout, False, storage, [account or f"wiki:{profile}"])
        (anatomy / "scopes.md").write_text(scopes.HEADER + row + "\n")

    def run():
        return fetch(env={"GILBERTO_UTILITY_PATH": utility.path})

    run.configure = configure
    return run


@pytest.mark.parametrize("layout, directory", [("tag", "_ingest"), ("folder", "scopes/work/_ingest")])
def test_scoped_capture_preserves_edits_on_repeat(capture, fetch, tree, layout, directory):
    capture.configure(layout=layout)
    code, out, _ = capture()
    assert code == 0
    [rel] = out["written"]
    path = fetch.root / rel
    assert path.parent == fetch.root / directory
    assert list(fetch.root.glob("**/_ingest/*.md")) == [path]
    fm, body = fetch.mod.frontmatter.parse(path.read_text())
    assert fm["source_profile"] == "wiki:team" and body == "Summary\n"
    assert fm["scope"] == "work" if layout == "tag" else "scope" not in fm
    path.write_bytes(path.read_bytes() + b"Local edits\r\n")
    before = tree(fetch.root)
    code, out, _ = capture()
    assert code == 0 and out["written"] == []
    assert out["skipped"] == [{"path": rel, "reason": "already-fetched"}]
    assert tree(fetch.root) == before


@pytest.mark.parametrize("profile, scope", [("other", "work"), ("team", "lab")])
def test_tagged_identity_includes_profile_and_scope(capture, fetch, profile, scope):
    capture.configure()
    [first] = capture()[1]["written"]
    original = (fetch.root / first).read_bytes()
    capture.configure(profile, scope)
    code, out, _ = capture()
    assert code == 0 and len(out["written"]) == 1
    second = out["written"][0]
    assert second != first and (fetch.root / first).read_bytes() == original
    fm, _ = fetch.mod.frontmatter.parse((fetch.root / second).read_text())
    assert (fm["source_profile"], fm["scope"]) == (f"wiki:{profile}", scope)
    [state] = fetch.root.rglob("_state.json")
    assert len(set(json.loads(state.read_text())[URL]["fetched"])) == 2


@pytest.mark.parametrize("invalid", [{"account": "wiki:other"}, {"storage": "copy"}, {"registered": "lab"}])
def test_invalid_scope_stops_before_dispatch(capture, fetch, utility, tree, invalid):
    capture.configure(**invalid)
    before = tree(fetch.root)
    code, out, _ = capture()
    assert not (Path(utility.path) / READER / "args.json").exists()
    assert code == 1 and out["written"] == [] and tree(fetch.root) == before
    [error] = out["errors"]
    assert error["code"] == "INVALID_SCOPE" and error["profile"] == "team" and error["reason"]


def test_failed_reread_reports_profile_and_preserves_capture(capture, fetch, utility, tree):
    capture.configure()
    assert capture()[0] == 0
    before = tree(fetch.root)
    utility(READER, code=1, stdout='{"errors":[{"code":"auth"}]}')
    code, out, _ = capture()
    assert code == 1 and out["written"] == out["skipped"] == [] and tree(fetch.root) == before
    [error] = out["errors"]
    assert error["code"] == "UTILITY_ERROR" and error["utility_code"] == "auth"
    assert error["profile"] == "team"


def test_failed_note_write_keeps_state_untouched(capture, fetch, tree):
    capture.configure()
    (fetch.root / "_ingest").write_text("occupied")
    before = tree(fetch.root)
    code, out, _ = capture()
    assert code == 1 and out["written"] == [] and tree(fetch.root) == before
    [error] = out["errors"]
    assert error["code"] == "WRITE_FAILED" and error["profile"] == "team"


@pytest.mark.parametrize("layout", ["folder", "tag"])
def test_scoped_path_writer_rejected_before_launch(capture, fetch, utility, tree, layout):
    capture.configure(layout=layout)
    utility(READER, [{"id": "page", "path": "_ingest/transcript.md"}])
    reader = Path(utility.path) / READER
    (reader / "SKILL.md").write_text("---\nname: utility-wiki-read\n---\n")
    script = reader / "script.py"
    script.write_text(
        "from pathlib import Path\nimport os\n"
        "root = Path(os.environ['GILBERTO_ROOT']) / '_ingest'\n"
        "root.mkdir()\n(root / 'transcript.md').write_text('private')\n"
        "(root / '_state.json').write_text('{}')\n" + script.read_text()
    )
    before = tree(fetch.root)
    code, out, _ = capture()
    assert code == 1 and out["written"] == []
    [error] = out["errors"]
    assert error["code"] == "UTILITY_ERROR" and error["profile"] == "team"
    assert tree(fetch.root) == before
    assert not (reader / "args.json").exists()


@pytest.mark.parametrize("layout, target", [("tag", "folder"), ("folder", "tag")])
def test_replay_reports_edited_ingest_after_scope_move(capture, fetch, tree, layout, target):
    capture.configure(layout=layout)
    [rel] = capture()[1]["written"]
    path = fetch.root / rel
    path.write_bytes(path.read_bytes() + b"Local edits\r\n")
    move = Path(__file__).resolve().parents[2] / "mechanic-scope-move/script.py"
    runpy.run_path(str(move))["_run"](["--slug=work", f"--to={target}"], {"GILBERTO_ROOT": str(fetch.root)})
    before = tree(fetch.root)
    code, out, _ = capture()
    assert code == 0 and out["written"] == []
    assert out["skipped"] == [{"path": rel, "reason": "already-fetched"}]
    assert path.read_bytes().endswith(b"Local edits\r\n") and tree(fetch.root) == before
