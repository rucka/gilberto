import json

import pytest
from act_helpers import DAY

GMAIL = '''#!/usr/bin/env python3
import json, os, sys, time
log = os.environ["FAKE_LOG"]
n = sum(1 for _ in open(log)) if os.path.exists(log) else 0
with open(log, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
mode, fails = os.environ.get("GMAIL_MODE", "ok"), int(os.environ.get("GMAIL_FAILS", "0"))
if mode != "ok" and n < fails:
    print(json.dumps({"errors": [{"code": mode}]}))
    sys.exit(1)
print(json.dumps({"items": [{"id": "r-123", "message": {"id": "m-9"}, "token": "ya29-secret"}]}))
if os.environ.get("GMAIL_LINGER"):  # EOF on pipes before exit: parent's Popen.wait(timeout) polls with time.sleep
    sys.stdout.flush(); os.close(1); os.close(2); time.sleep(float(os.environ["GMAIL_LINGER"]))
'''
BODY = {"to": "bob@example.com", "subject": "Hi Bob", "body": "hello"}


@pytest.fixture
def gmail(uskills):
    d = uskills / "utility-gmail-write"
    d.mkdir()
    (d / "script.py").write_text(GMAIL)


@pytest.fixture(autouse=True)
def nosleep(act_mod, monkeypatch):
    s = []
    monkeypatch.setattr(act_mod, "_sleep", s.append)
    return s


def itn(iid="g-1", **params):
    p = {**BODY, **params}
    return json.dumps({"id": iid, "action": "draft", "utility": "utility-gmail-write", "params": {k: v for k, v in p.items() if v is not None}})


def calls(fake_log):
    return fake_log.read_text().splitlines() if fake_log.exists() else []


def note(avault):
    return (avault / DAY).read_text()


# AC-1
def test_plan_shows_recipients_subject_preview_not_sent(act, gmail, avault, fake_log, tree):
    before = tree(avault)
    code, out, _ = act("plan", f"--intention={itn(body='x' * 500, cc='c@example.com')}")
    p = out["plan"]
    assert code == 0 and p["effect"] == "creates Gmail draft (not sent)"
    assert p["params"]["to"] == "bob@example.com" and p["params"]["cc"] == "c@example.com" and p["params"]["subject"] == "Hi Bob"
    assert p["params"]["body"] == "x" * 200 + "…"
    assert calls(fake_log) == [] and tree(avault) == before


def test_plan_short_body_verbatim(act, gmail):
    raw = itn(body="a\nb")
    _, out, _ = act("plan", f"--intention={raw}")
    assert out["plan"]["params"]["body"] == "a\nb"


# AC-2
def test_yes_creates_draft_and_traces_ref_without_content(act, gmail, avault, fake_log):
    code, out, _ = act("run", f"--intention={itn(cc='c@example.com')}", "--confirmed=yes")
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 1
    assert json.loads(calls(fake_log)[0]) == ["--to=bob@example.com", "--subject=Hi Bob", "--body=hello", "--cc=c@example.com"]
    n = note(avault)
    assert "draft — executed — utility-gmail-write — ref: r-123 <!-- id:g-1 -->" in n
    assert "ya29" not in n and "hello" not in n and "bob@example.com" not in n and "Hi Bob" not in n


def test_no_ref_when_utility_returns_no_id(act, gmail, avault, uskills):
    (uskills / "utility-gmail-write" / "script.py").write_text(GMAIL.replace('"id": "r-123", ', ""))
    act("run", f"--intention={itn()}", "--confirmed=yes")
    assert "draft — executed — utility-gmail-write <!--" in note(avault)


# AC-3
@pytest.mark.parametrize("answer", ["no", "", "YES", "y"])
def test_non_yes_declines(act, gmail, avault, fake_log, answer):
    code, out, _ = act("run", f"--intention={itn()}", f"--confirmed={answer}")
    assert code == 0 and out["status"] == "declined" and calls(fake_log) == []
    assert "draft — declined — utility-gmail-write" in note(avault)


# AC-4
def test_rate_limit_retries_then_succeeds(act, gmail, avault, fake_log, nosleep):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GMAIL_MODE": "rate-limit", "GMAIL_FAILS": "2"})
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 3 and nosleep == [0.5, 1.0]


def test_subprocess_wait_polling_not_counted_as_backoff(act, gmail, nosleep):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GMAIL_LINGER": "0.3"})
    assert code == 0 and out["status"] == "ok" and nosleep == []


def test_rate_limit_exhausted_fails(act, gmail, avault, fake_log):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GMAIL_MODE": "rate-limit", "GMAIL_FAILS": "9"})
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_FAILED" and out["errors"][0]["error"] == "rate-limit"
    assert len(calls(fake_log)) == 3 and "draft — failed — utility-gmail-write — error: rate-limit" in note(avault)


@pytest.mark.parametrize("c", ["auth", "not-found", "provider", "profile-unresolved"])
def test_non_retryable_errors(act, gmail, avault, fake_log, c, nosleep):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GMAIL_MODE": c, "GMAIL_FAILS": "9"})
    assert code == 1 and out["errors"][0]["error"] == c and len(calls(fake_log)) == 1 and nosleep == []
    assert f"failed — utility-gmail-write — error: {c}" in note(avault)


# AC-5
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_unattended_appends_pending_task_no_call(act, gmail, avault, fake_log, answer):
    code, out, _ = act("run", f"--intention={itn()}", f"--confirmed={answer}", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "pending" and calls(fake_log) == []
    tasks = (avault / "journey/tasks.md").read_text()
    assert "- [ ] pending confirmation: gmail:default draft — bob@example.com Hi Bob" in tasks
    assert "hello" not in tasks
    assert not (avault / DAY).exists()


def test_unattended_traced_id_skipped(act, gmail, avault, fake_log):
    act("run", f"--intention={itn()}", "--confirmed=yes")
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1
    assert not (avault / "journey/tasks.md").exists()


# AC-6
def test_idempotent_rerun(act, gmail, fake_log):
    act("run", f"--intention={itn()}", "--confirmed=yes")
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes")
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1


# AC-7
@pytest.mark.parametrize(
    "kw",
    [
        {"to": ""}, {"to": None}, {"to": 5}, {"to": "nobody"}, {"to": "a@b.c\nBcc: x@y.z"}, {"subject": None}, {"subject": 5}, {"subject": "a\r\nBcc: x@y.z"},
        {"body": ""}, {"body": None}, {"body": "x" * 100001}, {"cc": ""}, {"cc": "bad"}, {"bcc": "a@b.c\n"}, {"bcc": 5},
    ],
)
@pytest.mark.parametrize("cmd", [["plan"], ["run", "--confirmed=yes"]])
def test_invalid_draft_params(act, gmail, avault, fake_log, tree, kw, cmd):
    before = tree(avault)
    code, out, _ = act(cmd[0], f"--intention={itn(**kw)}", *cmd[1:])
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INTENTION"
    assert calls(fake_log) == [] and tree(avault) == before


def test_body_at_limit_ok(act, gmail):
    code, _, _ = act("plan", f"--intention={itn(body='x' * 100000)}")
    assert code == 0


def test_utility_missing(act, avault):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_NOT_FOUND"


# AC-8 draft only: no send path
def test_send_action_never_dispatched_as_send(act, gmail, fake_log):
    raw = json.dumps({"id": "g-2", "action": "send", "utility": "utility-gmail-write", "params": BODY})
    code, out, _ = act("run", f"--intention={raw}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INTENTION" and calls(fake_log) == []


# AC-8 draft only: unknown params are not forwarded as utility flags (r0-1)
@pytest.mark.parametrize("kw", [{"send": True}, {"send": False}, {"send": "yes"}, {"dry-run": 1}, {"attachment": "/etc/passwd"}, {"reply-to": "x@y.z"}, {"draft": "false"}])
@pytest.mark.parametrize("cmd", [["plan"], ["run", "--confirmed=yes"]])
def test_unknown_gmail_param_rejected(act, gmail, avault, fake_log, tree, kw, cmd):
    before = tree(avault)
    code, out, _ = act(cmd[0], f"--intention={itn(**kw)}", *cmd[1:])
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INTENTION"
    assert calls(fake_log) == [] and tree(avault) == before


def test_unknown_gmail_param_unattended_no_pending_task(act, gmail, avault, fake_log, tree):
    before = tree(avault)
    code, out, _ = act("run", f"--intention={itn(send=True)}", "--confirmed=yes", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INTENTION"
    assert calls(fake_log) == [] and tree(avault) == before


def test_allowed_gmail_params_still_forwarded(act, gmail, fake_log):
    kw = {"cc": "c@example.com", "bcc": "d@example.com", "profile": "work"}
    code, out, _ = act("run", f"--intention={itn(**kw)}", "--confirmed=yes")
    assert code == 0 and out["status"] == "ok"
    argv = json.loads(calls(fake_log)[0])
    assert "--profile=work" in argv and "--cc=c@example.com" in argv and "--bcc=d@example.com" in argv
    assert not any(a.startswith("--send") for a in argv)
