import datetime
import json
import os
import subprocess
import sys

import pytest
from sm_helpers import SCRIPT, note, put

W = ("--since=2026-03-10", "--until=2026-03-12")


def ent(t, s, e, link=None, title=None, type_="note", tags=(), created=None, updated=None):
    return {"entity": e, "source": s, "link": link or f"intelligence/{t}/{s}/{e}", "title": title or e,
            "type": type_, "tags": list(tags), "created": created, "updated": updated}


def snap(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def names(out):
    return [e["entity"] for t in out["topics"] for s in t["sources"] for e in s["entities"]]


EXPECTED_TOPICS = [
    {"topic": "Uncategorized", "sources": [{"source": "src", "entities": [
        ent("_uncategorized", "src", "u1", title="Loose", created="2026-03-12", updated="2026-03-12")]}]},
    {"topic": "health", "sources": [
        {"source": "acme", "entities": [
            ent("health", "acme", "e-created", created="2026-03-10", updated="2026-04-01"),
            ent("health", "acme", "e-in", title="In Window", tags=["a", "b"], created="2026-03-10", updated="2026-03-12"),
            ent("health", "acme", "e-updated", title="Heading", created="2026-01-01", updated="2026-03-12"),
            ent("health", "acme", "p", link="intelligence/health/acme/p/p", title="Promoted", created="2026-03-12", updated="2026-03-12"),
            ent("health", "acme", "e-head", title="Heading", created="2026-03-01", updated="2026-03-11"),
            ent("health", "acme", "e-tie", title="Heading", created="2026-03-01", updated="2026-03-11"),
        ]},
        {"source": "beta", "entities": [ent("health", "beta", "b1", title="Beta", created="2026-03-11", updated="2026-03-11")]},
    ]},
    {"topic": "work", "sources": [{"source": "acme", "entities": [
        ent("work", "acme", "w1", title="Work", created="2026-03-10", updated="2026-03-10")]}]},
]


def test_golden_json_grouping_sort_title_link(summarize):
    code, out = summarize(*W)
    assert code == 0
    assert out["status"] == "ok" and out["errors"] == []
    assert out["window"] == {"since": "2026-03-10", "until": "2026-03-12"}
    assert out["topics"] == EXPECTED_TOPICS


def test_skipped_reasons_and_run_continues(summarize):
    code, out = summarize(*W)
    assert code == 0 and out["status"] == "ok"
    assert sorted(out["skipped"], key=lambda s: s["path"]) == [
        {"path": "intelligence/health/acme/baddate.md", "reason": "INVALID_DATES"},
        {"path": "intelligence/health/acme/binary.md", "reason": "INVALID_ENCODING"},
        {"path": "intelligence/health/acme/nodates.md", "reason": "INVALID_DATES"},
    ]


def test_window_bounds_inclusive(summarize):
    _, out = summarize("--since=2026-03-12", "--until=2026-03-12")
    assert sorted(names(out)) == ["e-in", "e-updated", "p", "u1"]


def test_created_only_match(summarize):
    _, out = summarize("--since=2026-01-01", "--until=2026-01-01")
    assert sorted(names(out)) == ["e-out", "e-updated"]


def test_updated_only_match(summarize):
    _, out = summarize("--since=2026-04-01", "--until=2026-04-01")
    assert names(out) == ["e-created"]


def test_empty_window(summarize):
    code, out = summarize("--since=2030-01-01", "--until=2030-01-02")
    assert code == 0 and out["status"] == "ok" and out["topics"] == []
    assert out["window"] == {"since": "2030-01-01", "until": "2030-01-02"}


def test_read_only(summarize, svault):
    before = snap(svault)
    summarize(*W)
    summarize()
    assert snap(svault) == before


def test_default_window_today(summarize, svault):
    today = datetime.date.today().isoformat()
    put(svault, "intelligence/health/acme/now.md", note(today, today))
    code, out = summarize()
    assert code == 0 and out["window"] == {"since": today, "until": today}
    assert names(out) == ["now"]


@pytest.mark.parametrize("argv", [
    ("--since=2026-3-1",), ("--since=20260301",), ("--until=2026-02-30",), ("--since=x",),
    ("--since=2026-03-12", "--until=2026-03-10"), ("--bogus=1",), ("positional",),
])
def test_invalid_args(summarize, argv):
    code, out = summarize(*argv)
    assert code == 1
    assert out["status"] == "error" and out["window"] is None and out["topics"] == [] and out["skipped"] == []
    assert [e["code"] for e in out["errors"]] == ["INVALID_ARGS"]


def test_pillar_not_found(summarize, svault):
    import shutil
    shutil.rmtree(svault / "intelligence")
    code, out = summarize(*W)
    assert code == 1 and out["window"] is None and out["errors"][0]["code"] == "PILLAR_NOT_FOUND"


def test_invalid_path(summarize, tmp_path):
    code, out = summarize(*W, root=tmp_path / "nope")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"


def test_subprocess_smoke(svault):
    p = subprocess.run([sys.executable, str(SCRIPT), *W], capture_output=True, text=True,
                       env={**os.environ, "GILBERTO_ROOT": str(svault)})
    assert p.returncode == 0
    assert json.loads(p.stdout)["topics"] == EXPECTED_TOPICS
