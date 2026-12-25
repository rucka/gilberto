import datetime
import importlib.util
import json
from pathlib import Path

import pytest

from _lib import frontmatter

SKILLS = Path(__file__).resolve().parents[2]
SEED = SKILLS.parents[2] / "packages/vault-bootstrap/seed"
CONTACTS = [("people", "person"), ("companies", "company")]
NAMES = ["network-people", "network-companies", "network-level", "network-refresh-index", "me-update", "projects-status"]


@pytest.fixture
def invoke(capsys, vault):
    def run(name, *args, error=None):
        skill = "gilberto-" + (name if name.startswith("process-") else "capability-" + name)
        spec = importlib.util.spec_from_file_location(skill, SKILLS / skill / "script.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        capsys.readouterr()
        rc = mod.main(list(args), {"GILBERTO_ROOT": str(vault), "GILBERTO_SKILLS_DIR": str(SKILLS.parent)})
        out = json.loads(capsys.readouterr().out)
        assert rc == int(bool(error)), out
        assert [e["code"] for e in out["errors"]] == ([error] if error else []), out
        return out
    return run


@pytest.mark.parametrize("kind,type_", CONTACTS)
def test_contacts_crud_round_trip(vault, invoke, kind, type_):
    name = "network-" + kind
    rel = f"network/{kind}/ada.md"
    path = vault / rel
    create = (name, "create", "--slug=ada", '--frontmatter={"name":"Àda","topics":["health"]}', "--body=First")
    assert invoke(*create)["written"] == [rel]
    mtime = path.stat().st_mtime_ns
    assert invoke(*create)["skipped"] == [rel]
    assert path.stat().st_mtime_ns == mtime
    invoke(name, "create", "--slug=ada", "--body=Another", error="ALREADY_EXISTS")
    read = invoke(name, "read", "--slug=ada")
    assert read["frontmatter"]["type"] == type_
    assert read["frontmatter"]["name"] == "Àda"
    assert "First" in read["body"]
    assert read["link"] == f"[[network/{kind}/ada|ada]]"
    assert [r["link"] for r in invoke(name, "list")["entities"]] == [read["link"]]
    path.write_text(path.read_text() + "\nUser notes\n")
    update = (name, "update", "--slug=ada", '--frontmatter={"name":"Ada"}', "--body=Second")
    assert invoke(*update)["written"] == [rel]
    assert invoke(*update)["skipped"] == [rel]
    fm, body = frontmatter.parse(path.read_text())
    assert fm["name"] == "Ada" and fm["topics"] == ["health"]
    assert fm["created"] == read["frontmatter"]["created"]
    assert "Second" in body and "First" not in body and body.endswith("User notes\n")
    before = path.read_bytes()
    invoke(name, "delete", "--slug=ada", error="CONFIRM_REQUIRED")
    delete = (name, "delete", "--slug=ada", "--confirm")
    trash = vault / invoke(*delete)["snapshot"]
    assert not path.exists() and trash.read_bytes() == before
    assert invoke(*delete)["skipped"] == [rel]
    assert invoke(name, "list")["entities"] == []
    invoke(name, "read", "--slug=ada", error="NOT_FOUND")
    invoke(name, "update", "--slug=ada", "--body=x", error="NOT_FOUND")
    invoke(*create)
    assert vault / invoke(*delete)["snapshot"] != trash
    assert trash.read_bytes() == before


@pytest.mark.parametrize("kind,_", CONTACTS)
def test_relationship_registry(vault, invoke, mechanic, tree, kind, _):
    invoke("network-" + kind, "create", "--slug=ada")
    args = ("network-level", "--kind=" + kind, "--slug=ada", "--level=friend")
    before = tree(vault)
    invoke(*args, error="UNKNOWN_LEVEL")
    assert tree(vault) == before
    assert mechanic("forge-relationship-level", "--name=friend", "--criteria=Trusted")[0] == 0
    assert invoke(*args)["written"] == [f"network/{kind}/ada.md"]
    assert invoke(*args)["status"] == "skipped"
    assert invoke("network-" + kind, "read", "--slug=ada")["frontmatter"]["level"] == "friend"


@pytest.mark.parametrize("fields", [
    "[]", "{", '{"type":"company"}', '{"topics":1}', '{"created":"today"}',
    '{"updated":"today"}', '{"level":"invented"}', '{"bad\\nkey":1}',
])
def test_invalid_metadata_no_partial_write(vault, invoke, tree, fields):
    before = tree(vault)
    invoke("network-people", "create", "--slug=ada", "--frontmatter=" + fields, error="INVALID_FRONTMATTER")
    assert tree(vault) == before


def test_paths_and_types(vault, invoke, tree):
    invoke("network-people", "create", "--slug=../tmp", error="INVALID_SLUG")
    invoke("network-people", "update", "--slug=ada", error="INVALID_ARGS")
    invoke("network-people", "create", "--slug=ada")
    (vault / "network/companies").symlink_to(vault / "network/people", target_is_directory=True)
    before = tree(vault)
    invoke("network-companies", "create", "--slug=ada", error="INVALID_PATH")
    invoke("network-refresh-index", error="INVALID_PATH")
    assert tree(vault) == before
    path = vault / "network/people/ada.md"
    path.write_text(path.read_text().replace("person", "company"))
    invoke("network-people", "delete", "--slug=ada", "--confirm", error="INVALID_FRONTMATTER")
    assert path.exists()


def test_index_and_journey_links(vault, invoke):
    for kind, slug in [("people", "zoe"), ("companies", "acme"), ("people", "ada")]:
        invoke("network-" + kind, "create", "--slug=" + slug)
    rel = "network/_index.md"
    index = vault / rel
    assert invoke("network-refresh-index")["written"] == [rel]
    assert invoke("network-refresh-index")["skipped"] == [rel]
    text = index.read_text()
    assert text.index("people/ada") < text.index("people/zoe")
    template = "anatomy/templates/journey/day/day.md"
    (vault / template).parent.mkdir(parents=True)
    (vault / template).write_bytes((SEED / template).read_bytes())
    date = datetime.date.today()
    invoke("journey-daily-link-day", f"--date={date}")
    day = (vault / f"journey/{date:%Y/%m}/{date}.md").read_text()
    for link in ("[[network/people/ada|ada]]", "[[network/companies/acme|acme]]"):
        assert link in day and link in text
    index.write_text(text + "Personal\n")
    invoke("network-people", "delete", "--slug=ada", "--confirm")
    invoke("network-refresh-index")
    assert "people/ada" not in index.read_text() and index.read_text().endswith("Personal\n")


def test_me_update_preserves_manual_context(vault, invoke):
    me = vault / "me/me.md"
    note = (SEED / "skeleton/me/me.md").read_text().replace("{{DATE}}", "2026-01-01")
    me.write_bytes((note + "\nPrivate\n").replace("\n", "\r\n").encode())
    args = ("me-update", "--body=Languages", '--frontmatter={"topics":["health"]}')
    assert invoke(*args)["written"] == ["me/me.md"]
    assert invoke(*args)["skipped"] == ["me/me.md"]
    invoke("me-update", "--body=Goals")
    assert b"Private\r\n" in me.read_bytes() and b"\n" not in me.read_bytes().replace(b"\r\n", b"")
    fm, body = frontmatter.parse(me.read_text())
    assert "Goals" in body and "Languages" not in body
    assert fm["topics"] == ["health"] and fm["created"] == "2026-01-01"
    me.write_text(me.read_text() + "<!-- gilberto:context -->")
    before = me.read_bytes()
    invoke(*args, error="INVALID_CONTEXT")
    assert me.read_bytes() == before


def test_project_rollup_read_only(vault, invoke, tree):
    for name, status in [("a/a", "open"), ("a/one", "done"), ("a/one/one", "old"),
                         ("b/b", None), ("b/two/two", "open"), ("_uncategorized/three", None)]:
        path = vault / f"projects/{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(frontmatter.dump({"type": "project-index", "status": status}, "text"))
    before = tree(vault)
    out = invoke("projects-status")
    assert out == invoke("projects-status")
    assert out["written"] == [] and tree(vault) == before
    assert out["counts"] == {"open": 2, "done": 1, "unspecified": 1}
    assert {p["link"] for p in out["projects"]} == {
        "[[projects/a/a|a]]", "[[projects/a/one|one]]", "[[projects/b/two/two|two]]",
        "[[projects/_uncategorized/three|three]]",
    }


def test_manifest_and_reflect_dispatch(vault, invoke):
    names = ["gilberto-capability-" + n for n in NAMES]
    manifest = json.loads((SKILLS.parent / ".claude-plugin/plugin.json").read_text())
    for skill in names:
        assert f"./skills/{skill}" in manifest["skills"]
        assert f"name: {skill}\n" in (SKILLS / skill / "SKILL.md").read_text()
    for rel in ["anatomy/playbooks/reflect/day/core.md", "anatomy/templates/journey/day/day.md"]:
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_bytes((SEED / rel).read_bytes())
    (vault / "anatomy/playbooks/reflect/day/entities.md").write_text(
        '---\nevent: "day"\ndispatch_to: ' + json.dumps(names) + '\n---\n')
    steps = invoke("process-reflect", "day", "prepare")["agentSteps"]
    assert set(names) <= {s["step"] for s in steps if s["installed"]}


@pytest.mark.parametrize("extra", ["name: one\nname: two", "name:\n  - retained", 'name: "<!-- gilberto:context -->"'])
def test_ambiguous_metadata_never_corrupts_notes(vault, invoke, extra):
    invoke("network-people", "create", "--slug=ada", "--body=Original")
    path = vault / "network/people/ada.md"
    path.write_text(path.read_text().replace("topics: []", f"topics: []\n{extra}"))
    old = path.read_bytes()
    invoke("network-people", "update", "--slug=ada", '--frontmatter={"name":"Edited"}', error="INVALID_FRONTMATTER")
    assert path.read_bytes() == old


def test_malformed_input_is_atomic(vault, invoke, tree):
    before = tree(vault)
    invoke("network-people", "create", "--slug=ada", '--frontmatter={"name":"<!-- gilberto:context -->"}', error="INVALID_FRONTMATTER")
    invoke("network-people", "create", "--slug=ada", "--body=<!-- /gilberto:context -->", error="INVALID_CONTEXT")
    invoke("me-update", error="INVALID_ARGS")
    invoke("network-people", "delete", "--slug=ada", "--conf", error="INVALID_ARGS")
    assert tree(vault) == before
    assert invoke("projects-status")["projects"] == []
    assert invoke("network-people", "list")["entities"] == []


def test_invalid_encoding_and_failed_writes_leave_notes(vault, invoke, monkeypatch):
    from _lib import atomic_write

    def fail(*args):
        raise OSError("disk full")

    path = vault / "me/me.md"
    path.write_bytes(b"\xff")
    invoke("me-update", "--body=Test", error="INVALID_ENCODING")
    assert path.read_bytes() == b"\xff"
    monkeypatch.setattr(atomic_write, "atomic_write", fail)
    invoke("network-people", "create", "--slug=ada", error="IO_ERROR")
    assert not (vault / "network/people").exists()
