import hashlib
import json
import os
import subprocess
import sys
from datetime import date

import pytest
from ri_helpers import END, SCRIPT, START, mtimes, put, tree

TODAY = date.today().isoformat()
PILLAR = "intelligence/intelligence.md"

PILLAR_BLOCK = f"""{START}
## Topics

- [[intelligence/health/health|health]] (3)
- [[intelligence/work/work|work]] (1)

## Uncategorized

- [[intelligence/_uncategorized/src/u1|u1]]
{END}"""

HEALTH_BLOCK = f"""{START}
### acme

- [[intelligence/health/acme/e1|e1]]
- [[intelligence/health/acme/e2|e2]]

### beta

- [[intelligence/health/beta/p/p|p]]
{END}"""


def block(text):
    return text[text.index(START) : text.index(END) + len(END)]


def test_ac1_pillar_block_golden(refresh, ivault):
    code, out, _ = refresh()
    assert code == 0 and out["status"] == "ok" and out["errors"] == []
    assert block((ivault / PILLAR).read_text()) == PILLAR_BLOCK
    assert PILLAR in out["written"]


def test_ac1_excluded_never_listed(refresh, ivault):
    refresh()
    text = (ivault / PILLAR).read_text() + (ivault / "intelligence/health/health.md").read_text()
    for bad in ("_other", "Bad_Dir", ".hid", "loose", "notes", "hidden", "acme|acme", "empty"):
        assert bad not in text


def test_ac1_uncategorized_logged(refresh):
    _, _, err = refresh()
    assert "_uncategorized" in err


def test_ac1_no_uncategorized_section_when_absent(refresh, ivault):
    import shutil

    shutil.rmtree(ivault / "intelligence/_uncategorized")
    refresh()
    assert "Uncategorized" not in (ivault / PILLAR).read_text()


def test_ac2_topic_block_golden_and_promoted(refresh, ivault):
    refresh()
    assert block((ivault / "intelligence/health/health.md").read_text()) == HEALTH_BLOCK
    assert "[[intelligence/work/acme/w1|w1]]" in (ivault / "intelligence/work/work.md").read_text()


def test_sort_is_codepoint(refresh, ivault):
    for s in ("b", "B", "a"):
        put(ivault, f"intelligence/work/{s.lower()}x/{s}1.md")
    put(ivault, "intelligence/work/acme/Z.md")
    refresh()
    text = (ivault / "intelligence/work/work.md").read_text()
    assert text.index("Z|Z") < text.index("w1|w1")
    assert text.index("### acme") < text.index("### ax") < text.index("### bx")


def test_ac3_idempotent_bytes_and_mtime(refresh, ivault):
    refresh()
    before, mt = tree(ivault), mtimes(ivault)
    code, out, err = refresh()
    assert code == 0 and out["status"] == "skipped" and out["written"] == [] and out["skipped"]
    assert "skipped (idempotent)" in err
    assert tree(ivault) == before and mtimes(ivault) == mt


def test_ac4_only_block_and_updated_change(refresh, ivault):
    refresh()
    p = ivault / "intelligence/health/health.md"
    text = p.read_text()
    p.write_text(text.replace("---\n", '---\nconnectors: ["x"]\n', 1).replace("# Health", "# Health\n\nuser top").replace(f'updated: "{TODAY}"', 'updated: "2026-01-01"') + "\nuser tail\n")
    put(ivault, "intelligence/health/acme/e3.md")
    before = p.read_text()
    code, out, _ = refresh()
    after = p.read_text()
    assert code == 0 and "intelligence/health/health.md" in out["written"]
    assert 'connectors: ["x"]' in after and "user top" in after and after.endswith("\nuser tail\n")
    assert "[[intelligence/health/acme/e3|e3]]" in after
    strip = lambda t: (t[: t.index(START)], t[t.index(END) :])
    assert strip(after)[1] == strip(before)[1]
    head_b, head_a = strip(before)[0].splitlines(), strip(after)[0].splitlines()
    diff = [(a, b) for a, b in zip(head_b, head_a) if a != b]
    assert len(head_a) == len(head_b) and len(diff) == 1 and diff[0][1] == f'updated: "{TODAY}"'


def test_pillar_user_content_survives(refresh, ivault):
    refresh()
    text = (ivault / PILLAR).read_text()
    assert "mine\n" in text and text.startswith("---\ntype: intelligence-index\n") and text.index("mine") < text.index(START)


def test_block_absent_appended_at_end(refresh, ivault):
    before = (ivault / PILLAR).read_text()
    refresh()
    after = (ivault / PILLAR).read_text()
    assert after.startswith(before.replace("updated: '2026-01-01'", f'updated: "{TODAY}"')) and after.endswith(END + "\n")


def test_change_detection_by_sha256(refresh, ivault):
    refresh()
    cur = block((ivault / PILLAR).read_text())
    assert hashlib.sha256(cur.encode()).hexdigest() == hashlib.sha256(PILLAR_BLOCK.encode()).hexdigest()


def test_ac5_topic_note_from_builtin_default(refresh, ivault):
    code, out, _ = refresh()
    text = (ivault / "intelligence/work/work.md").read_text()
    assert text.startswith(f'---\ntype: "intelligence-topic"\ntopics: ["work"]\ncreated: "{TODAY}"\nupdated: "{TODAY}"\n---\n\n# Work\n')
    assert "intelligence/work/work.md" in out["written"]


def test_ac5_topic_note_from_template(refresh, ivault):
    put(ivault, "anatomy/templates/intelligence/topic/topic.md", "---\ntype: custom\ntopics: [{{SLUG}}]\n---\n\n# {{TITLE}} T\n")
    refresh()
    text = (ivault / "intelligence/work/work.md").read_text()
    assert text.startswith("---\ntype: custom\n") and "# Work T" in text and START in text


def test_pillar_note_missing_created(refresh, ivault):
    (ivault / PILLAR).unlink()
    code, out, _ = refresh()
    text = (ivault / PILLAR).read_text()
    assert code == 0 and text.startswith('---\ntype: "intelligence-index"\n') and PILLAR in out["written"] and PILLAR_BLOCK in text


def test_empty_topic(refresh, ivault):
    (ivault / "intelligence/void").mkdir()
    refresh()
    assert "- [[intelligence/void/void|void]] (0)" in (ivault / PILLAR).read_text()
    assert "_no entities_" in block((ivault / "intelligence/void/void.md").read_text())


@pytest.mark.parametrize(
    "bad",
    [f"{START}\nx\n", f"{END}\nx\n", f"{START}\na\n{END}\n{START}\nb\n{END}\n", f"{END}\n{START}\n"],
)
def test_malformed_markers_invalid_index_nothing_written(refresh, ivault, bad):
    p = ivault / "intelligence/health/health.md"
    p.write_text("---\ntype: x\n---\n" + bad)
    before = tree(ivault)
    code, out, _ = refresh()
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INDEX" and out["written"] == []
    assert tree(ivault) == before


def test_pillar_missing(refresh, ivault, tmp_path):
    import shutil

    shutil.rmtree(ivault / "intelligence")
    code, out, _ = refresh()
    assert code == 1 and out["errors"][0]["code"] == "PILLAR_NOT_FOUND"
    assert not (ivault / "intelligence").exists()


def test_write_failure_rolls_back(refresh, ivault, monkeypatch):
    import importlib.util

    refresh()
    put(ivault, "intelligence/health/acme/e3.md")
    put(ivault, "intelligence/new/s/n1.md")
    before = tree(ivault)
    real = os.replace
    calls = []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == 3:
            raise OSError("disk full")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    code, out, _ = refresh()
    monkeypatch.setattr(os, "replace", real)
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and len(calls) >= 3
    assert tree(ivault) == before


def test_invalid_vault_root(refresh, tmp_path):
    code, out, _ = refresh(root=tmp_path / "nope")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"


def test_subprocess_smoke(ivault):
    env = {**os.environ, "GILBERTO_ROOT": str(ivault)}
    run = lambda: subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env)
    p = run()
    out = json.loads(p.stdout)
    assert p.returncode == 0 and set(out) == {"status", "written", "skipped", "errors"} and out["status"] == "ok"
    p2 = run()
    assert json.loads(p2.stdout)["status"] == "skipped" and "skipped (idempotent)" in p2.stderr
