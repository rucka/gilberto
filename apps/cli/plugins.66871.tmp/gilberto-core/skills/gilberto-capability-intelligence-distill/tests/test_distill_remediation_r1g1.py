import json

import pytest

from distill_helpers import DAY, result

LINK = "intelligence/health/acme/e1"
# every separator str.splitlines() honours: a todo holding one is not a single line
SEPARATORS = ["\n", "\r\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


def apply(drun, todo_text):
    return drun("apply", f"--date={DAY}", stdin=json.dumps(result(todos=[{"todo": todo_text, "link": LINK}])))


@pytest.mark.parametrize("sep", SEPARATORS, ids=[repr(s) for s in SEPARATORS])
def test_trailing_line_separator_rejected(drun, dvault, sep):
    code, _, out = apply(drun, f"call doctor{sep}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_RESULT"
    assert not (dvault / "journey" / "tasks.md").exists()


@pytest.mark.parametrize("sep", ["\n", "\u2028"])
def test_trailing_separator_twice_never_writes(drun, dvault, sep):
    for _ in range(2):
        code, _, out = apply(drun, f"call doctor{sep}")
        assert code == 1 and out["errors"][0]["code"] == "INVALID_RESULT"
    assert not (dvault / "journey" / "tasks.md").exists()
