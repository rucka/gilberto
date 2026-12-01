import json

from distill_helpers import DAY, result

L1 = "intelligence/health/acme/e1"
GHOST = "intelligence/health/acme/ghost"


def test_contradiction_ghost_link_rejected_nothing_written(drun, dvault):
    data = result(contradictions=[{"a": "x", "b": "y", "links": [L1, GHOST]}], todos=[{"todo": "call doctor", "link": L1}])
    code, _, out = drun("apply", f"--date={DAY}", stdin=json.dumps(data))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_LINK"
    assert GHOST in out["errors"][0]["links"]
    assert not (dvault / "journey" / "tasks.md").exists()


def test_scan_unknown_flag_rejected(drun):
    code, _, out = drun("scan", "--bogus")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_apply_unknown_flag_rejected(drun, dvault):
    code, _, out = drun("apply", f"--date={DAY}", "--bogus", stdin=json.dumps(result()))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    assert not (dvault / "journey" / "tasks.md").exists()
