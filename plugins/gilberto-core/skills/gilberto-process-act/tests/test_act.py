import json
import re

import pytest
from act_helpers import DAY, LINKS, intention, put

TRACE = re.compile(r"^- 10:15 fetch feed — (\w+) — utility-fake( — error: \S+)? <!-- id:i-1 -->$", re.M)


def note(avault):
    return (avault / DAY).read_text()


def calls(fake_log):
    return [json.loads(x) for x in fake_log.read_text().splitlines()] if fake_log.exists() else []


# AC-1
def test_plan_renders_and_executes_nothing(act, avault, fake_log, tree):
    before = tree(avault)
    code, out, _ = act("plan", f"--intention={intention(params={'url': 'https://x.test', 'api-token': 's3cret'})}")
    assert code == 0 and out["status"] == "planned"
    assert out["plan"]["utility"] == "utility-fake" and out["plan"]["params"] == {"url": "https://x.test", "api-token": "***"}
    assert "fake" in out["plan"]["effect"] and "s3cret" not in json.dumps(out)
    assert calls(fake_log) == [] and tree(avault) == before


# AC-7
@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        json.dumps({"action": "a", "utility": "utility-fake", "params": {}}),
        intention(id=""),
        intention(action=5),
        intention(params=[1]),
        intention(params={"k": {"n": 1}}),
        intention(params={"Bad Key": "v"}),
        intention(id="a b"),
        intention(utility="../etc"),
        intention(utility="utility-fake/../x"),
        intention(action="a\nb"),
    ],
)
@pytest.mark.parametrize("cmd", [["plan"], ["run", "--confirmed=yes"]])
def test_invalid_intention(act, avault, fake_log, tree, raw, cmd):
    before = tree(avault)
    code, out, _ = act(cmd[0], f"--intention={raw}", *cmd[1:])
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INTENTION"
    assert calls(fake_log) == [] and tree(avault) == before


@pytest.mark.parametrize("cmd", [["plan"], ["run", "--confirmed=yes"], ["run", "--confirmed=no"]])
def test_unknown_utility(act, avault, tree, cmd):
    before = tree(avault)
    code, out, _ = act(cmd[0], f"--intention={intention(utility='utility-nope')}", *cmd[1:])
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_NOT_FOUND" and tree(avault) == before


def test_bad_command_and_args(act):
    assert act("go")[1]["errors"][0]["code"] == "INVALID_ARGS"
    assert act("plan")[1]["errors"][0]["code"] == "INVALID_ARGS"


# AC-2
def test_confirmed_executes_and_traces(act, avault, fake_log):
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 0 and out["status"] == "ok" and out["result"] == {"items": [{"id": "1"}]}
    assert calls(fake_log) == [["--url=https://x.test/feed"]]
    text = note(avault)
    m = TRACE.search(text)
    assert m and m.group(1) == "executed" and out["written"] == [DAY]
    assert text.index("## Actions") > text.index("## Links") and "https://x.test" not in text.split("## Actions")[1]


def test_param_encoding(act, fake_log):
    act("run", f"--intention={intention(params={'a': 1, 'on': True, 'off': False, 'r': 1.5})}", "--confirmed=yes")
    assert calls(fake_log) == [["--a=1", "--on", "--r=1.5"]]


def test_run_requires_confirmed_flag(act, avault, fake_log, tree):
    before = tree(avault)
    code, out, _ = act("run", f"--intention={intention()}")
    assert code == 1 and out["errors"][0]["code"] == "CONFIRMATION_REQUIRED"
    assert calls(fake_log) == [] and tree(avault) == before


# AC-3
@pytest.mark.parametrize("answer", ["no", "y", "", "yes please", "YES", "sure"])
def test_non_yes_declines(act, avault, fake_log, answer):
    code, out, _ = act("run", f"--intention={intention()}", f"--confirmed={answer}")
    assert code == 0 and out["status"] == "declined"
    assert calls(fake_log) == [] and TRACE.search(note(avault)).group(1) == "declined"


# AC-4
@pytest.mark.parametrize(
    "flag,err",
    [("--exit", "exit-2"), ("--badjson", "bad-output"), ("--errors", "provider"), ("--errors0", "soft")],
)
def test_failure_traced(act, avault, flag, err):
    code, out, _ = act("run", f"--intention={intention(params={flag.lstrip('-'): True})}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_FAILED" and out["errors"][0]["error"] == err
    m = TRACE.search(note(avault))
    assert m.group(1) == "failed" and m.group(2) == f" — error: {err}"


def test_utility_timeout_traced(act, avault, act_mod, monkeypatch):
    import subprocess

    def boom(*a, **k):
        if "utility-fake" in str(a[0]):
            raise subprocess.TimeoutExpired(a[0], 1)
        return real(*a, **k)

    real = subprocess.run
    monkeypatch.setattr(act_mod.subprocess, "run", boom)
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["error"] == "timeout" and "failed" in note(avault)


# AC-5
USER = "---\ntype: journey-day\n---\n\n# day\n\n## Summary\n\nmine\n\n## Links\n\n" + LINKS + "\n\n## Tail\n\nkeep\n"


def test_actions_section_added_bytes_stable(act, avault):
    put(avault, DAY, USER)
    act("run", f"--intention={intention()}", "--confirmed=yes")
    text = note(avault)
    assert text.startswith(USER) and TRACE.search(text[len(USER) :])
    assert text[len(USER) :].startswith("\n## Actions\n\n<!-- gilberto:actions -->\n")


def test_existing_heading_without_block(act, avault):
    src = USER.replace("## Tail", "## Actions\n\nnotes\n\n## Tail")
    put(avault, DAY, src)
    act("run", f"--intention={intention()}", "--confirmed=yes")
    text = note(avault)
    a = text.index("## Actions")
    assert "notes\n" in text[a:] and text.index("<!-- gilberto:actions -->") > a
    assert text.index("<!-- /gilberto:actions -->") < text.index("## Tail") and text.endswith("keep\n")
    assert text.replace(text[text.index("<!-- gilberto:actions -->") : text.index("<!-- /gilberto:actions -->\n") + len("<!-- /gilberto:actions -->\n")], "").replace("\n\n\n", "\n\n") == src


def test_existing_block_appends_line_only(act, avault):
    act("run", f"--intention={intention(id='a')}", "--confirmed=yes")
    t1 = note(avault)
    act("run", f"--intention={intention(id='b', action='other')}", "--confirmed=no")
    t2 = note(avault)
    end = "<!-- /gilberto:actions -->"
    assert t2.replace("- 10:15 other — declined — utility-fake <!-- id:b -->\n", "") == t1 and t2.count(end) == 1
    assert t2.index("id:b") < t2.index(end)


def test_crlf_note_preserved(act, avault):
    put(avault, DAY, USER.replace("\n", "\r\n"))
    act("run", f"--intention={intention()}", "--confirmed=yes")
    raw = (avault / DAY).read_bytes()
    assert raw.startswith(USER.replace("\n", "\r\n").encode()) and b"\n" not in raw.replace(b"\r\n", b"")


def test_day_note_created_when_missing(act, avault):
    assert not (avault / DAY).exists()
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 0 and "## Briefing" in note(avault) and "## Links" in note(avault) and "## Actions" in note(avault)


# AC-6
def test_idempotent_by_id(act, avault, fake_log):
    act("run", f"--intention={intention()}", "--confirmed=yes")
    t1 = note(avault)
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == [DAY]
    assert note(avault) == t1 and len(calls(fake_log)) == 1
    act("run", f"--intention={intention()}", "--confirmed=no")
    assert note(avault) == t1


def test_distinct_ids_both_traced(act, avault):
    act("run", f"--intention={intention(id='a')}", "--confirmed=yes")
    act("run", f"--intention={intention(id='ab')}", "--confirmed=yes")
    assert "id:a -->" in note(avault) and "id:ab -->" in note(avault)


# edge cases
def test_non_utf8_note_blocks_execution(act, avault, fake_log):
    put(avault, DAY, b"---\n---\n\xff\xfe\n## Links\n")
    before = (avault / DAY).read_bytes()
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING"
    assert calls(fake_log) == [] and (avault / DAY).read_bytes() == before


def test_unpaired_markers_block_execution(act, avault, fake_log):
    put(avault, DAY, USER + "\n<!-- gilberto:actions -->\n")
    before = (avault / DAY).read_bytes()
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INDEX"
    assert calls(fake_log) == [] and (avault / DAY).read_bytes() == before


def test_link_day_missing_blocks_execution(act, act_mod, fake_log, monkeypatch, tmp_path):
    monkeypatch.setattr(act_mod, "LINK_DAY", "gilberto-capability-nope")
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "STEP_MISSING" and calls(fake_log) == []


def test_trace_write_failure_reports_loudly_with_result(act, act_mod, avault, fake_log, monkeypatch):
    class Boom:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def mkdir(self, p):
            pass

        def write(self, *a):
            raise OSError("disk full")

    monkeypatch.setattr(act_mod, "Transaction", Boom)
    code, out, err = act("run", f"--intention={intention()}", "--confirmed=yes")
    e = out["errors"][0]
    assert code == 1 and e["code"] == "TRACE_WRITE_FAILED" and e["result"] == {"items": [{"id": "1"}]} and e["status"] == "executed"
    assert len(calls(fake_log)) == 1 and "TRACE_WRITE_FAILED" in err


def test_no_secrets_in_trace(act, avault):
    act("run", f"--intention={intention(params={'password': 'hunter2', 'url': 'u'})}", "--confirmed=yes")
    assert "hunter2" not in note(avault)
