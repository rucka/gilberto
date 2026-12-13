import json

import pytest
from act_helpers import intention

DAY1 = "journey/2026/03/2026-03-05.md"
CORRUPT = {"append": lambda b: b + b"caf\xe9\n", "prepend": lambda b: b"\xff" + b}


def run(act, now, **kw):
    return act("run", f"--intention={intention(**kw)}", "--confirmed=yes", env={"GILBERTO_NOW": now})


def calls(fake_log):
    return [json.loads(x) for x in fake_log.read_text().splitlines()] if fake_log.exists() else []


def corrupt_day1(act, avault, how):
    assert run(act, "2026-03-05T10:00:00")[1]["status"] == "ok"
    p = avault / DAY1
    p.write_bytes(CORRUPT[how](p.read_bytes()))
    return p.read_bytes()


# W7 — an unreadable earlier note that carries the id trace never lets the id execute again
@pytest.mark.parametrize("how", list(CORRUPT))
def test_traced_id_in_unreadable_earlier_note_not_reexecuted(act, avault, fake_log, how):
    corrupt_day1(act, avault, how)
    code, out, _ = run(act, "2026-03-06T10:00:00")
    refused = out["status"] == "skipped" or any(e.get("code") == "INVALID_ENCODING" for e in out.get("errors", []))
    assert refused and len(calls(fake_log)) == 1
