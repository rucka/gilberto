import os
import subprocess
import sys

import pytest
from rs_helpers import SCRIPT, ent, put

START, END = "<!-- gilberto:state -->", "<!-- /gilberto:state -->"
NOTE = "intelligence/intelligence.md"


def read(root):
    return (root / NOTE).read_text()


def block(text):
    return text[text.index(START) : text.index(END) + len(END)]


def test_counts_last_ingest_and_stale(svault, state):
    code, out, _ = state("--date=2026-07-10")
    assert code == 0 and out["status"] == "ok" and out["written"] == [NOTE]
    assert out["state"] == {
        "topics": 3, "sources": 3, "entities": 4, "uncategorized": 1, "lastIngest": "2026-07-01",
        "stale": [{"topic": "empty", "lastActivity": "never"}, {"topic": "old", "lastActivity": "2026-03-01"}],
    }
    text = read(svault)
    assert block(text) == f"""{START}
## State

- Topics: 3
- Sources: 3
- Entities: 4
- Uncategorized: 1
- Last ingest: 2026-07-01

### Stale topics

- [[intelligence/empty/empty|empty]] (never)
- [[intelligence/old/old|old]] (2026-03-01)
{END}"""
    assert text.startswith("---\ntype: intelligence-index\ncreated: '2026-01-01'\nupdated: \"2026-07-10\"\n---\n\n# intelligence\n\nmine\n")


def test_threshold_boundary_and_pref(svault, state):
    put(svault, "anatomy/preferences.md", "## Thresholds\n\n- `topic-stale-days: 130` — x\n")
    _, out, _ = state("--date=2026-07-10")  # cutoff 2026-03-02: old (03-01) stale, fresh not
    assert [s["topic"] for s in out["state"]["stale"]] == ["empty", "old"]
    put(svault, "anatomy/preferences.md", "## Thresholds\n\n- `topic-stale-days: 131` — x\n")
    _, out, _ = state("--date=2026-07-10")  # cutoff 2026-03-01: equal is not older
    assert [s["topic"] for s in out["state"]["stale"]] == ["empty"]


def test_invalid_threshold_default_logged(svault, state):
    put(svault, "anatomy/preferences.md", "## Thresholds\n\n- `topic-stale-days: abc`\n")
    _, out, err = state("--date=2026-07-10")
    assert "invalid topic-stale-days" in err and "default 30" in err
    assert [s["topic"] for s in out["state"]["stale"]] == ["empty", "old"]


def test_never_ingest_and_no_stale(tmp_path, state):
    root = tmp_path / "v"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    code, out, _ = state("--date=2026-07-10", root=root)
    assert code == 0 and out["state"]["lastIngest"] == "never" and out["state"]["stale"] == []
    text = read(root)
    assert "type: \"intelligence-index\"" in text and "- Last ingest: never" in text and "_no stale topics_" in text


def test_idempotent(svault, state):
    state("--date=2026-07-10")
    before = read(svault)
    mtime = (svault / NOTE).stat().st_mtime_ns
    code, out, err = state("--date=2026-07-10")
    assert code == 0 and out["status"] == "skipped" and out["written"] == [NOTE] * 0 and out["skipped"] == [NOTE]
    assert "skipped (idempotent)" in err and read(svault) == before and (svault / NOTE).stat().st_mtime_ns == mtime


def test_coexists_with_index_block(svault, state, index_run):
    index_run()
    state("--date=2026-07-10")
    both = read(svault)
    assert "<!-- gilberto:index -->" in both and START in both
    index_run()
    assert block(read(svault)) == block(both)
    code, out, _ = state("--date=2026-07-10")
    assert out["status"] == "skipped"
    assert "<!-- gilberto:index -->" in read(svault)


def test_only_block_and_updated_change(svault, state):
    state("--date=2026-07-10")
    first = read(svault)
    put(svault, "intelligence/fresh/s/new.md", ent("2026-07-09"))
    state("--date=2026-07-11")
    second = read(svault)
    strip = lambda t: t.replace(block(t), "").replace('updated: "2026-07-10"', "").replace('updated: "2026-07-11"', "")
    assert strip(first) == strip(second) and block(first) != block(second)


@pytest.mark.parametrize("text", [f"{START}\nx\n", f"{END}\n{START}\n", f"{START}\n{END}\n{START}\n{END}\n"])
def test_invalid_state_markers(svault, state, text):
    p = svault / NOTE
    p.write_text(text)
    code, out, _ = state("--date=2026-07-10")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_STATE" and p.read_text() == text


def test_undated_and_unparseable_entities(svault, state):
    put(svault, "intelligence/odd/s/nodate.md", "plain\n")
    put(svault, "intelligence/odd/s/bad.md", ent("not-a-date"))
    (svault / "intelligence/odd/s/binary.md").write_bytes(b"\xff\xfe\x00")
    code, out, err = state("--date=2026-07-10")
    assert code == 0 and out["state"]["entities"] == 7
    assert {"topic": "odd", "lastActivity": "never"} in out["state"]["stale"]
    assert "no dates: intelligence/odd/s/nodate" in err and "unreadable entity" in err


def test_non_utf8_note(svault, state):
    p = svault / NOTE
    p.write_bytes(b"\xff\xfe")
    code, out, _ = state("--date=2026-07-10")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING" and p.read_bytes() == b"\xff\xfe"


def test_pillar_missing(tmp_path, state):
    root = tmp_path / "v"
    root.mkdir()
    code, out, _ = state(root=root)
    assert code == 1 and out["errors"][0]["code"] == "PILLAR_NOT_FOUND"


@pytest.mark.parametrize("arg", ["--date=2026-13-01", "--date=26-1-1", "--date=", "--bogus"])
def test_invalid_args(svault, state, arg):
    code, out, _ = state(arg)
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS" and START not in read(svault)


def test_default_date_today_cli(svault):
    r = subprocess.run([sys.executable, str(SCRIPT)], env={**os.environ, "GILBERTO_ROOT": str(svault)}, capture_output=True, text=True)
    assert r.returncode == 0 and '"state"' in r.stdout


def test_write_failure_rolls_back(svault, state, monkeypatch):
    import _lib.atomic_write as aw

    before = read(svault)
    monkeypatch.setattr(aw.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    code, out, _ = state("--date=2026-07-10")
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and read(svault) == before
