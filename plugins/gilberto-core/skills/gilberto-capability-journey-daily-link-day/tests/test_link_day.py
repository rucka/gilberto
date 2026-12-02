import datetime
import json
import os
import subprocess
import sys

from ld_helpers import SCRIPT, entity, put

D = "2026-03-05"
NOTE = f"journey/2026/03/{D}.md"
S, E = "<!-- gilberto:day-links -->", "<!-- /gilberto:day-links -->"


def snap(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_ac1_creates_note_from_template(linkday, dvault):
    code, out, _ = linkday(f"--date={D}")
    assert code == 0 and out["status"] == "ok" and out["errors"] == []
    assert NOTE in out["written"]
    text = (dvault / NOTE).read_text()
    today = datetime.date.today().isoformat()
    assert text.startswith(f'---\ntype: "journey-day"\ntopics: []\ncreated: "{today}"\nupdated: "{today}"\n---\n')
    assert [l for l in text.splitlines() if l.startswith("## ")] == ["## Briefing", "## Summary", "## Links"]
    assert f"{S}\n_no entities_\n{E}" in text and text.index(S) > text.index("## Links")


def test_ac2_links_entities_sorted_by_pillar(linkday, dvault):
    entity(dvault, "projects/beta/beta.md")
    entity(dvault, "projects/alpha/alpha.md", created="2020-01-01", updated=D)
    entity(dvault, "intelligence/health/src/e1.md")
    entity(dvault, "network/people/ann/ann.md")
    entity(dvault, "projects/old/old.md", created="2026-03-04")
    linkday(f"--date={D}")
    block = (dvault / NOTE).read_text().split(S)[1].split(E)[0]
    assert block == (
        "\n### intelligence\n\n- [[intelligence/health/src/e1|e1]]\n\n"
        "### network\n\n- [[network/people/ann/ann|ann]]\n\n"
        "### projects\n\n- [[projects/alpha/alpha|alpha]]\n- [[projects/beta/beta|beta]]\n"
    )


def test_exclusions(linkday, dvault):
    entity(dvault, "projects/ok/ok.md")
    entity(dvault, "projects/.hidden.md")
    entity(dvault, "projects/_drafts/d.md")
    entity(dvault, "projects/_uncategorized/u.md")
    entity(dvault, "projects/projects.md")
    entity(dvault, "projects/idx/other.md", type_="projects-index")
    entity(dvault, "intelligence/intelligence.md")
    entity(dvault, "intelligence/health/health.md")
    entity(dvault, "intelligence/health/src/src.md")
    entity(dvault, "intelligence/health/src/e/e.md")
    entity(dvault, "journey/2026/03/other.md")
    entity(dvault, "anatomy/templates/x.md")
    put(dvault, "projects/ok/.ok.json", "{}")
    put(dvault, "projects/ok/notes.txt")
    linkday(f"--date={D}")
    links = [l for l in (dvault / NOTE).read_text().splitlines() if l.startswith("- [[")]
    assert links == ["- [[intelligence/health/src/e/e|e]]", "- [[projects/_uncategorized/u|u]]", "- [[projects/ok/ok|ok]]"]


def test_ac3_idempotent(linkday, dvault):
    entity(dvault, "projects/a/a.md")
    linkday(f"--date={D}")
    before = snap(dvault)
    code, out, err = linkday(f"--date={D}")
    assert code == 0 and out["status"] == "skipped" and out["written"] == [] and out["skipped"] == [NOTE]
    assert "skipped (idempotent)" in err and snap(dvault) == before


def test_ac4_user_content_byte_stable(linkday, dvault):
    linkday(f"--date={D}")
    note = dvault / NOTE
    text = note.read_text().replace("## Briefing\n", "## Briefing\n\nmy briefing  \n").replace("## Summary\n", "## Summary\n\nsummary\n") + "\ntrailing free text\n"
    note.write_text(text)
    entity(dvault, "projects/a/a.md")
    linkday(f"--date={D}")
    new = note.read_text()
    pre_old, rest = text.split(S)
    _, post_old = rest.split(E)
    pre_new, rest_new = new.split(S)
    _, post_new = rest_new.split(E)
    assert pre_new == pre_old and post_new == post_old
    assert "- [[projects/a/a|a]]" in new and "_no entities_" not in new


def test_ac4_only_block_and_updated_change(linkday, dvault):
    note = dvault / NOTE
    note.parent.mkdir(parents=True)
    old_fm = '---\ntype: "journey-day"\ntopics: [a, b]\nmood: "calm"\ncreated: "2020-01-01"\nupdated: "2020-01-02"\n---\n'
    body = f"\n## Briefing\n\nmine  \n\n## Links\n\n{S}\n_no entities_\n{E}\n\n## Summary\n\ntext\n"
    note.write_text(old_fm + body)
    entity(dvault, "projects/a/a.md")
    linkday(f"--date={D}")
    today = datetime.date.today().isoformat()
    new = note.read_text()
    assert new == (old_fm + body).replace('updated: "2020-01-02"', f'updated: "{today}"').replace("_no entities_", "### projects\n\n- [[projects/a/a|a]]")


def test_additive_never_prunes(linkday, dvault):
    entity(dvault, "projects/a/a.md")
    linkday(f"--date={D}")
    (dvault / "projects/a/a.md").unlink()
    entity(dvault, "projects/b/b.md")
    linkday(f"--date={D}")
    links = [l for l in (dvault / NOTE).read_text().splitlines() if l.startswith("- [[")]
    assert links == ["- [[projects/a/a|a]]", "- [[projects/b/b|b]]"]


def test_ac5_default_today(linkday, dvault):
    t = datetime.date.today()
    code, out, _ = linkday()
    assert code == 0
    assert f"journey/{t:%Y}/{t:%m}/{t.isoformat()}.md" in out["written"]


def test_invalid_date(linkday, dvault):
    before = snap(dvault)
    for bad in ("2026-13-01", "2026-3-5", "x", "2026-02-30"):
        code, out, _ = linkday(f"--date={bad}")
        assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    code, out, _ = linkday("--bogus")
    assert out["errors"][0]["code"] == "INVALID_ARGS" and snap(dvault) == before


def test_template_missing(linkday, dvault):
    (dvault / "anatomy/templates/journey/day/day.md").unlink()
    before = snap(dvault)
    code, out, _ = linkday(f"--date={D}")
    assert code == 1 and out["errors"][0]["code"] == "TEMPLATE_NOT_FOUND"
    assert snap(dvault) == before and not (dvault / "journey/2026").exists()


def test_unpaired_and_duplicate_markers(linkday, dvault):
    linkday(f"--date={D}")
    note = dvault / NOTE
    good = note.read_text()
    for bad in (good.replace(E, ""), good + f"\n{S}\n{E}\n"):
        note.write_text(bad)
        before = snap(dvault)
        code, out, _ = linkday(f"--date={D}")
        assert code == 1 and out["errors"][0]["code"] == "INVALID_INDEX" and snap(dvault) == before


def test_non_utf8_day_note(linkday, dvault):
    p = dvault / NOTE
    p.parent.mkdir(parents=True)
    p.write_bytes(b"---\ntype: x\n---\n\xff\xfe\n")
    code, out, _ = linkday(f"--date={D}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING" and p.read_bytes().endswith(b"\xff\xfe\n")


def test_unparseable_entity_skipped_and_logged(linkday, dvault):
    put(dvault, "projects/bad/bad.md", "---\nno end\n")
    (dvault / "projects/bin").mkdir()
    (dvault / "projects/bin/bin.md").write_bytes(b"\xff\xfe")
    entity(dvault, "projects/ok/ok.md")
    code, out, err = linkday(f"--date={D}")
    assert code == 0
    assert "projects/bad/bad.md" in err and "projects/bin/bin.md" in err
    assert "- [[projects/ok/ok|ok]]" in (dvault / NOTE).read_text()


def test_write_failure_rolls_back(linkday, dvault, monkeypatch):
    import _lib.atomic_write as aw

    def boom(path, data):
        raise OSError("disk full")

    monkeypatch.setattr(aw, "atomic_write", boom)
    before = snap(dvault)
    code, out, _ = linkday(f"--date={D}")
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED"
    assert snap(dvault) == before and not (dvault / "journey/2026").exists()


def test_subprocess_smoke(dvault):
    entity(dvault, "projects/a/a.md")
    r = subprocess.run([sys.executable, str(SCRIPT), f"--date={D}"], capture_output=True, text=True, env={**os.environ, "GILBERTO_ROOT": str(dvault)})
    out = json.loads(r.stdout)
    assert r.returncode == 0 and out["status"] == "ok" and NOTE in out["written"]
