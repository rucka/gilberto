import json

import pytest
from act_helpers import intention

DAY1 = "journey/2026/03/2026-03-05.md"
S, E = b"<!-- gilberto:actions -->", b"<!-- /gilberto:actions -->"


def _dup(b):
    i, j = b.index(S), b.index(E) + len(E)
    return b[:j] + b"\n" + b[i:j] + b[j:]


def _inv(b):
    i, j = b.index(S), b.index(E)
    return b[:i] + E + b[i + len(S) : j] + S + b[j + len(E) :]


BREAK = {
    "no-end": lambda b: b.replace(E, b""),
    "no-start": lambda b: b.replace(S, b""),
    "duplicated": _dup,
    "inverted": _inv,
}


def run(act, now, **kw):
    return act("run", f"--intention={intention(**kw)}", "--confirmed=yes", env={"GILBERTO_NOW": now})


def calls(fake_log):
    return [json.loads(x) for x in fake_log.read_text().splitlines()] if fake_log.exists() else []


def break_day1(act, avault, how):
    assert run(act, "2026-03-05T10:00:00")[1]["status"] == "ok"
    p = avault / DAY1
    p.write_bytes(BREAK[how](p.read_bytes()))
    assert b"<!-- id:i-1 -->" in p.read_bytes()
    return p.read_bytes()


# W8 — an earlier note with unpaired markers that carries the id trace never lets the id execute again
@pytest.mark.parametrize("how", list(BREAK))
def test_traced_id_in_unpaired_earlier_note_not_reexecuted(act, avault, fake_log, how):
    break_day1(act, avault, how)
    code, out, _ = run(act, "2026-03-06T10:00:00")
    refused = out["status"] == "skipped" or any(e.get("code") == "INVALID_INDEX" for e in out.get("errors", []))
    assert refused and len(calls(fake_log)) == 1
