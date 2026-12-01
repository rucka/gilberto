import json

from distill_helpers import DAY, result

LINK = "intelligence/health/acme/e1"


def apply(drun, todo_text):
    return drun("apply", f"--date={DAY}", stdin=json.dumps(result(todos=[{"todo": todo_text, "link": LINK}])))


def test_single_line_todo_still_written_once(drun, dvault):
    for expected_written in (1, 0):
        code, _, out = apply(drun, "call doctor")
        assert code == 0 and len(out["written"]) == expected_written
    lines = (dvault / "journey" / "tasks.md").read_text().splitlines()
    assert lines.count("- [ ] call doctor — [[intelligence/health/acme/e1|e1]]") == 1
