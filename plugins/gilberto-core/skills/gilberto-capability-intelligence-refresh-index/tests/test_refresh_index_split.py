import os
import subprocess
import sys
from datetime import date

import pytest
from ri_helpers import END, SCRIPT, START, mtimes, put, tree

TODAY = date.today().isoformat()
PILLAR = "intelligence/intelligence.md"


def block(root, rel):
    text = (root / rel).read_text()
    return text[text.index(START) : text.index(END) + len(END)]


def wrap(body):
    return f"{START}\n{body}\n{END}"


def test_ac2_small_topic_identical_to_109(refresh, svault):
    refresh(root=svault)
    assert block(svault, "intelligence/small/small.md") == wrap("### s\n\n- [[intelligence/small/s/a|a]]\n- [[intelligence/small/s/b|b]]")
    assert not (svault / "intelligence/small/s/s.md").exists()


def test_ac3_topic_block_lists_sources(refresh, svault):
    code, out, _ = refresh(root=svault)
    assert code == 0 and out["errors"] == []
    assert block(svault, "intelligence/big/big.md") == wrap("- [[intelligence/big/notes/notes|notes]] (1)\n- [[intelligence/big/tg/tg|tg]] (6)")


def test_ac3_source_note_created_with_entities(refresh, svault):
    refresh(root=svault)
    text = (svault / "intelligence/big/notes/notes.md").read_text()
    assert text.startswith(f'---\ntype: "intelligence-index"\ncreated: "{TODAY}"\nupdated: "{TODAY}"\n---\n\n# notes\n')
    assert block(svault, "intelligence/big/notes/notes.md") == wrap("- [[intelligence/big/notes/n1|n1]]")
    assert "_draft" not in (svault / "intelligence/big/big.md").read_text() + text


def test_ac4_recursive_buckets(refresh, svault):
    refresh(root=svault)
    i = "intelligence/big/tg"
    assert block(svault, f"{i}/tg.md") == wrap(f"- [[{i}/_index/2026|2026]] (6)")
    assert block(svault, f"{i}/_index/2026.md") == wrap(f"- [[{i}/_index/2026-01|2026-01]] (2)\n- [[{i}/_index/2026-02|2026-02]] (4)")
    assert block(svault, f"{i}/_index/2026-01.md") == wrap(f"- [[{i}/2026-01-01-a|2026-01-01-a]]\n- [[{i}/2026-01-02-a|2026-01-02-a]]")
    assert block(svault, f"{i}/_index/2026-02.md") == wrap("\n".join(f"- [[{i}/_index/2026-02-0{d}|2026-02-0{d}]] (1)" for d in (1, 2, 3, 4)))
    assert block(svault, f"{i}/_index/2026-02-03.md") == wrap(f"- [[{i}/2026-02-03-a|2026-02-03-a]]")
    text = (svault / f"{i}/_index/2026.md").read_text()
    assert text.startswith(f'---\ntype: "intelligence-index"\ncreated: "{TODAY}"') and "# 2026\n" in text


def test_ac4_user_content_and_connectors_preserved(refresh, svault):
    refresh(root=svault)
    text = (svault / "intelligence/big/tg/tg.md").read_text()
    assert 'connectors: ["x"]' in text and "user top" in text and text.index("user top") < text.index(START)
    assert f'updated: "{TODAY}"' in text


def test_ac5_uncategorized_overflow(refresh, svault):
    refresh(root=svault)
    assert "## Uncategorized\n\n- [[intelligence/_uncategorized/u/u|u]] (4)\n" in (svault / PILLAR).read_text()
    assert block(svault, "intelligence/_uncategorized/u/u.md") == wrap("- [[intelligence/_uncategorized/u/_index/x|x]] (4)")
    assert block(svault, "intelligence/_uncategorized/u/_index/x.md") == wrap("\n".join(f"- [[intelligence/_uncategorized/u/_index/x{i}|x{i}]] (1)" for i in range(1, 5)))


def test_ac5_uncategorized_within_limit_unchanged(refresh, svault):
    os.unlink(svault / "intelligence/_uncategorized/u/x4.md")
    refresh(root=svault)
    assert "- [[intelligence/_uncategorized/u/x1|x1]]\n" in (svault / PILLAR).read_text()
    assert not (svault / "intelligence/_uncategorized/u/u.md").exists()


def test_ac6_idempotent_bytes_and_mtime(refresh, svault):
    refresh(root=svault)
    before, mt = tree(svault), mtimes(svault)
    code, out, err = refresh(root=svault)
    assert code == 0 and out["status"] == "skipped" and out["written"] == []
    assert "skipped (idempotent)" in err
    assert tree(svault) == before and mtimes(svault) == mt


def test_ac1_threshold_absent_default_no_split_logged(refresh, svault):
    os.unlink(svault / "anatomy/preferences.md")
    _, _, err = refresh(root=svault)
    assert "default 200" in err
    assert not (svault / "intelligence/big/tg/_index").exists() and not (svault / "intelligence/big/notes/notes.md").exists()


@pytest.mark.parametrize("bad", ["0", "abc", "-2", "2.5"])
def test_ac1_threshold_invalid_default_logged(refresh, svault, bad):
    put(svault, "anatomy/preferences.md", f"## Thresholds\n\n`index-max-entries: {bad}`\n")
    _, _, err = refresh(root=svault)
    assert "default 200" in err and not (svault / "intelligence/big/tg/_index").exists()


def test_stale_sub_index_logged_not_deleted(refresh, svault):
    stale = put(svault, "intelligence/big/tg/_index/zzz.md", "old\n")
    _, _, err = refresh(root=svault)
    assert "stale sub-index: intelligence/big/tg/_index/zzz.md" in err and stale.read_text() == "old\n"
    assert "stale sub-index: intelligence/big/tg/_index/2026.md" not in err


def test_stale_when_threshold_raised(refresh, svault):
    refresh(root=svault)
    put(svault, "anatomy/preferences.md", "## Thresholds\n\n`index-max-entries: 50`\n")
    _, out, err = refresh(root=svault)
    assert "stale sub-index: intelligence/big/tg/_index/2026.md" in err
    assert "[[intelligence/big/tg/_2026" not in (svault / "intelligence/big/big.md").read_text()
    assert "### tg" in block(svault, "intelligence/big/big.md")


def test_index_dir_never_entity_or_source(refresh, svault):
    refresh(root=svault)
    refresh(root=svault)
    big = (svault / "intelligence/big/big.md").read_text()
    assert "_index" not in big.split(START)[1].split("tg/tg")[0]
    put(svault, "intelligence/small/_index/k.md")
    put(svault, "intelligence/small/s/_index/k.md")
    refresh(root=svault)
    assert "_index" not in block(svault, "intelligence/small/small.md")


def test_unsplittable_logged(refresh, svault):
    for n in ("ab", "ab-1", "ab-2", "ab-3"):
        put(svault, f"intelligence/big/odd/{n}.md")
    _, _, err = refresh(root=svault)
    assert "unsplittable bucket: intelligence/big/odd/_index/ab" in err
    assert block(svault, "intelligence/big/odd/_index/ab.md").count("[[") == 4


def test_write_failure_rolls_back_new_notes(refresh, svault, monkeypatch):
    before = tree(svault)
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == 5:
            raise OSError("disk full")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    code, out, _ = refresh(root=svault)
    monkeypatch.setattr(os, "replace", real)
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and len(calls) >= 5
    assert tree(svault) == before


def test_subprocess_smoke_split(svault):
    env = {**os.environ, "GILBERTO_ROOT": str(svault)}
    run = lambda: subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env)
    assert run().returncode == 0 and (svault / "intelligence/big/tg/_index/2026.md").is_file()
    assert "skipped (idempotent)" in run().stderr
