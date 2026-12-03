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


# C6 — the same unpaired earlier note (carrying i-1) does not block a different id
@pytest.mark.parametrize("how", list(BREAK))
def test_unpaired_traced_note_does_not_block_other_id(act, avault, fake_log, how):
    assert run(act, "2026-03-05T10:00:00")[1]["status"] == "ok"
    p = avault / DAY1
    p.write_bytes(BREAK[how](p.read_bytes()))
    before = p.read_bytes()
    code, out, _ = run(act, "2026-03-06T10:00:00", id="b")
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 2
    assert p.read_bytes() == before
