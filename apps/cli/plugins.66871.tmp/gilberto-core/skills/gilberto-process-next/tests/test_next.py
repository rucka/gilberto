import subprocess
import sys

import pytest
from next_helpers import NOW, SCRIPT, note

EVOLVE = (
    "## Summary\n\n<!-- gilberto:evolve -->\n### Evolution proposals\n\n"
    "- topic `cooking` — 3 <!-- gilberto:evolve-item {\"kind\": \"topic\"} -->\n  - [ ] accept\n  - [ ] reject\n"
    "<!-- /gilberto:evolve -->\n"
)


def texts(out):
    return [o["text"] for o in out["options"]]


def test_ranks_all_three_sources(nxt, nvault):
    (nvault / "journey" / "tasks.md").write_text("# Tasks\n- [ ] call dentist\n- [x] done thing\n- [ ] pending confirmation: slack:x send — hi\n")
    note(nvault, "2026-03-05", "## Journal\n- [ ] write report\n\n" + EVOLVE)
    code, out = nxt(f"--date={NOW}")
    assert code == 0 and out["status"] == "ok"
    assert [(o["source"], o["score"]) for o in out["options"]] == [
        ("task", 70), ("review", 67), ("task", 50), ("journey", 47)
    ]
    assert [o["rank"] for o in out["options"]] == [1, 2, 3, 4]
    assert "cooking" in out["options"][1]["text"] and "gilberto:evolve-item" not in out["options"][1]["text"]
    assert "done thing" not in " ".join(texts(out))
    assert all(set(o) == {"rank", "id", "source", "text", "score"} for o in out["options"])


def test_window_excludes_old_days(nxt, nvault):
    note(nvault, "2026-02-26", "- [ ] too old\n")
    note(nvault, "2026-02-27", "- [ ] edge in\n")
    code, out = nxt(f"--date={NOW}")
    assert texts(out) == ["edge in"] and out["window"] == {"since": "2026-02-27", "until": NOW}


def test_recency_orders_journey(nxt, nvault):
    note(nvault, "2026-03-01", "- [ ] older\n")
    note(nvault, "2026-03-05", "- [ ] newer\n")
    assert texts(nxt(f"--date={NOW}")[1]) == ["newer", "older"]


def test_limit_default_and_flag(nxt, nvault):
    (nvault / "journey" / "tasks.md").write_text("".join(f"- [ ] t{i}\n" for i in range(8)))
    assert len(nxt(f"--date={NOW}")[1]["options"]) == 5
    assert texts(nxt(f"--date={NOW}", "--limit=2")[1]) == ["t0", "t1"]


@pytest.mark.parametrize("argv", [["--limit=0"], ["--limit=x"], ["--date=2026-3-5"], ["--bogus"]])
def test_invalid_args(nxt, argv):
    code, out = nxt(*argv)
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_empty_vault_ok(nxt, nvault):
    code, out = nxt(f"--date={NOW}")
    assert code == 0 and out["status"] == "ok" and out["options"] == []


def test_checked_and_nested_in_evolve_not_journey(nxt, nvault):
    note(nvault, "2026-03-05", "- [x] done\n\n" + EVOLVE)
    out = nxt(f"--date={NOW}")[1]
    assert [o["source"] for o in out["options"]] == ["review"]


def test_read_only(nxt, nvault, tree):
    (nvault / "journey" / "tasks.md").write_text("- [ ] a\n")
    note(nvault, "2026-03-05", EVOLVE)
    before = tree(nvault)
    nxt(f"--date={NOW}")
    assert tree(nvault) == before


def test_invalid_encoding(nxt, nvault):
    (nvault / "journey" / "tasks.md").write_bytes(b"\xff\xfe- [ ] x")
    code, out = nxt(f"--date={NOW}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING"


def test_invalid_root(nxt, tmp_path):
    code, out = nxt(root=tmp_path / "missing")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"


def test_subprocess_smoke(nvault):
    (nvault / "journey" / "tasks.md").write_text("- [ ] a\n")
    r = subprocess.run([sys.executable, str(SCRIPT), "rank", f"--date={NOW}"], capture_output=True, text=True, env={"GILBERTO_ROOT": str(nvault)})
    assert r.returncode == 0 and '"text": "a"' in r.stdout
