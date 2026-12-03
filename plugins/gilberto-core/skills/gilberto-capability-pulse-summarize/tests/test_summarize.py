import datetime
import json
import os
import shutil
import subprocess
import sys

import pytest
from sm_helpers import SCRIPT, note, put

W = ("--since=2026-03-10", "--until=2026-03-12")


def ent(s, e, link=None, title=None, type_="note", tags=(), created=None, updated=None, redacted=False):
    return {"entity": e, "link": link or f"pulse/{s}/{e}", "title": title or e, "type": type_,
            "tags": list(tags), "created": created, "updated": updated, "redacted": redacted}


def snap(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def names(out):
    return [e["entity"] for s in out["subs"] for e in s["entities"]]


EXPECTED_SUBS = [
    {"sub": "Uncategorized", "entities": [
        ent("_uncategorized", "u1", title="Loose", created="2026-03-12", updated="2026-03-12")]},
    {"sub": "medical", "entities": [
        ent("medical", "m1", title="Blood panel", type_="lab", created="2026-03-11", updated="2026-03-11", redacted=True),
        ent("medical", "m2", title="m2", created="2026-03-10", updated="2026-03-10", redacted=True),
    ]},
    {"sub": "ratko", "entities": [
        ent("ratko", "r1", title="Walk", created="2026-03-12", updated="2026-03-12"),
        ent("ratko", "r-sens", title="Vet visit", created="2026-03-11", updated="2026-03-11", redacted=True),
    ]},
    {"sub": "wearable", "entities": [
        ent("wearable", "w-created", created="2026-03-10", updated="2026-04-01"),
        ent("wearable", "p", link="pulse/wearable/p/p", title="Promoted", created="2026-03-12", updated="2026-03-12"),
        ent("wearable", "w-in", title="Sleep", type_="metric", tags=["oura", "sleep"], created="2026-03-10", updated="2026-03-12"),
        ent("wearable", "w-updated", title="Heading", created="2026-01-01", updated="2026-03-12"),
        ent("wearable", "w-head", title="Heading", created="2026-03-01", updated="2026-03-11"),
        ent("wearable", "w-tie", title="Heading", created="2026-03-01", updated="2026-03-11"),
    ]},
]


def test_golden_json_grouping_sort_title_link(summarize):
    code, out = summarize(*W)
    assert code == 0
    assert out["status"] == "ok" and out["errors"] == []
    assert out["window"] == {"since": "2026-03-10", "until": "2026-03-12"}
    assert out["subs"] == EXPECTED_SUBS


def test_skipped_reasons_and_run_continues(summarize):
    code, out = summarize(*W)
    assert code == 0 and out["status"] == "ok"
    assert sorted(out["skipped"], key=lambda s: s["path"]) == [
        {"path": "pulse/wearable/baddate.md", "reason": "INVALID_DATES"},
        {"path": "pulse/wearable/binary.md", "reason": "INVALID_ENCODING"},
        {"path": "pulse/wearable/nodates.md", "reason": "INVALID_DATES"},
    ]


def test_sub_discovered_from_tree_not_hardcoded(summarize, pvault):
    put(pvault, "pulse/newsub/n1.md", note("2026-03-11", "2026-03-11"))
    _, out = summarize(*W)
    assert [s["sub"] for s in out["subs"]] == ["Uncategorized", "medical", "newsub", "ratko", "wearable"]


def test_window_bounds_inclusive(summarize):
    _, out = summarize("--since=2026-03-12", "--until=2026-03-12")
    assert sorted(names(out)) == ["p", "r1", "u1", "w-in", "w-updated"]


def test_created_only_match(summarize):
    _, out = summarize("--since=2026-01-01", "--until=2026-01-01")
    assert sorted(names(out)) == ["w-out", "w-updated"]


def test_updated_only_match(summarize):
    _, out = summarize("--since=2026-04-01", "--until=2026-04-01")
    assert names(out) == ["w-created"]


def test_empty_window_ac3(summarize):
    code, out = summarize("--since=2030-01-01", "--until=2030-01-02")
    assert code == 0 and out["status"] == "ok" and out["subs"] == []
    assert out["window"] == {"since": "2030-01-01", "until": "2030-01-02"}


def test_sub_without_entities_in_window_omitted(summarize):
    _, out = summarize("--since=2026-03-10", "--until=2026-03-10")
    assert "ratko" not in [s["sub"] for s in out["subs"]]


def test_redaction_ac4_no_body_in_output(summarize):
    code, out = summarize(*W)
    raw = json.dumps(out)
    assert "SECRET" not in raw and "LDL" not in raw
    red = {e["entity"]: e for s in out["subs"] for e in s["entities"]}
    assert red["m2"]["redacted"] and red["m2"]["title"] == "m2"
    assert red["r-sens"]["redacted"] and red["r-sens"]["tags"] == []
    assert red["m1"]["tags"] == []
    assert not red["r1"]["redacted"] and not red["w-in"]["redacted"]


def test_redaction_set_exactly_medical_or_sensitive(summarize):
    _, out = summarize(*W)
    assert sorted(e["entity"] for s in out["subs"] for e in s["entities"] if e["redacted"]) == ["m1", "m2", "r-sens"]


def test_read_only_ac6(summarize, pvault):
    before = snap(pvault)
    _, first = summarize(*W)
    _, second = summarize(*W)
    summarize()
    assert first == second
    assert snap(pvault) == before


def test_default_window_today_ac5(summarize, pvault):
    today = datetime.date.today().isoformat()
    put(pvault, "pulse/wearable/now.md", note(today, today))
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
    assert out["status"] == "error" and out["window"] is None and out["subs"] == [] and out["skipped"] == []
    assert [e["code"] for e in out["errors"]] == ["INVALID_ARGS"]


def test_pillar_not_found(summarize, pvault):
    shutil.rmtree(pvault / "pulse")
    code, out = summarize(*W)
    assert code == 1 and out["window"] is None and out["errors"][0]["code"] == "PILLAR_NOT_FOUND"


def test_invalid_path(summarize, tmp_path):
    code, out = summarize(*W, root=tmp_path / "nope")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"


def test_unreadable_entity_skipped(summarize, monkeypatch):
    real = open

    def fake(path, *a, **k):
        if str(path).endswith("pulse/ratko/r1.md"):
            raise PermissionError(13, "denied")
        return real(path, *a, **k)

    monkeypatch.setattr("builtins.open", fake)
    code, out = summarize(*W)
    assert code == 0
    assert {"path": "pulse/ratko/r1.md", "reason": "UNREADABLE"} in out["skipped"]
    assert "r1" not in names(out)


def test_subprocess_smoke(pvault):
    p = subprocess.run([sys.executable, str(SCRIPT), *W], capture_output=True, text=True,
                       env={**os.environ, "GILBERTO_ROOT": str(pvault)})
    assert p.returncode == 0
    assert json.loads(p.stdout)["subs"] == EXPECTED_SUBS
