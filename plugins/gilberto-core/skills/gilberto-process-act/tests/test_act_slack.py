import json

import pytest
from act_helpers import DAY, put

SLACK = '''#!/usr/bin/env python3
import json, os, sys
log = os.environ["FAKE_LOG"]
n = sum(1 for _ in open(log)) if os.path.exists(log) else 0
with open(log, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
mode, fails = os.environ.get("SLACK_MODE", "ok"), int(os.environ.get("SLACK_FAILS", "0"))
if mode != "ok" and n < fails:
    print(json.dumps({"errors": [{"code": mode}]}))
    sys.exit(1)
print(json.dumps({"items": [{"ts": "1700000000.000100", "permalink": "https://x.slack.com/archives/C1/p1", "token": "xoxb-secret"}]}))
'''
BODY = {"channel": "#general", "text": "hello"}


@pytest.fixture
def slack(uskills):
    d = uskills / "utility-slack-send"
    d.mkdir()
    (d / "script.py").write_text(SLACK)


@pytest.fixture(autouse=True)
def nosleep(act_mod, monkeypatch):
    s = []
    monkeypatch.setattr(act_mod.time, "sleep", s.append)
    return s


def itn(iid="s-1", **params):
    p = {**BODY, **params}
    return json.dumps({"id": iid, "action": "send", "utility": "utility-slack-send", "params": {k: v for k, v in p.items() if v is not None}})


def calls(fake_log):
    return fake_log.read_text().splitlines() if fake_log.exists() else []


def note(avault):
    return (avault / DAY).read_text()


# AC-1
def test_plan_shows_channel_preview_thread_effect(act, slack, avault, fake_log, tree):
    before = tree(avault)
    code, out, _ = act("plan", f"--intention={itn(text='x' * 500, thread='1.2')}")
    p = out["plan"]
    assert code == 0 and p["effect"] == "posts to Slack"
    assert p["params"]["channel"] == "#general" and p["params"]["thread"] == "1.2"
    assert p["params"]["text"] == "x" * 200 + "…"
    assert calls(fake_log) == [] and tree(avault) == before


def test_plan_short_text_verbatim(act, slack):
    raw = itn(text="a\nb")
    _, out, _ = act("plan", f"--intention={raw}")
    assert out["plan"]["params"]["text"] == "a\nb"


# AC-2
def test_yes_executes_and_traces_ref_without_token(act, slack, avault, fake_log):
    code, out, _ = act("run", f"--intention={itn(thread='1.2')}", "--confirmed=yes")
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 1
    assert json.loads(calls(fake_log)[0]) == ["--channel=#general", "--text=hello", "--thread=1.2"]
    n = note(avault)
    assert "send — executed — utility-slack-send — ref: https://x.slack.com/archives/C1/p1 <!-- id:s-1 -->" in n
    assert "xoxb" not in n and "hello" not in n


def test_ts_ref_when_no_permalink(act, slack, avault, uskills):
    (uskills / "utility-slack-send" / "script.py").write_text(SLACK.replace('"permalink": "https://x.slack.com/archives/C1/p1", ', ""))
    act("run", f"--intention={itn()}", "--confirmed=yes")
    assert "— ref: 1700000000.000100 <!--" in note(avault)


# AC-3
@pytest.mark.parametrize("answer", ["no", "", "YES", "y"])
def test_non_yes_declines(act, slack, avault, fake_log, answer):
    code, out, _ = act("run", f"--intention={itn()}", f"--confirmed={answer}")
    assert code == 0 and out["status"] == "declined" and calls(fake_log) == []
    assert "send — declined — utility-slack-send" in note(avault)


# AC-4
def test_rate_limit_retries_then_succeeds(act, slack, avault, fake_log, nosleep):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"SLACK_MODE": "rate-limit", "SLACK_FAILS": "2"})
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 3 and nosleep == [0.5, 1.0]
    assert "executed" in note(avault)


def test_rate_limit_exhausted_fails(act, slack, avault, fake_log):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"SLACK_MODE": "rate-limit", "SLACK_FAILS": "9"})
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_FAILED" and out["errors"][0]["error"] == "rate-limit"
    assert len(calls(fake_log)) == 3 and "send — failed — utility-slack-send — error: rate-limit" in note(avault)


# AC-5
@pytest.mark.parametrize("c", ["auth", "not-found", "provider", "profile-unresolved"])
def test_non_retryable_errors(act, slack, avault, fake_log, c, nosleep):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"SLACK_MODE": c, "SLACK_FAILS": "9"})
    assert code == 1 and out["errors"][0]["error"] == c and len(calls(fake_log)) == 1 and nosleep == []
    assert f"failed — utility-slack-send — error: {c}" in note(avault)


def test_timeout_not_retried(act, slack, act_mod, monkeypatch):
    import subprocess

    n = []
    real = subprocess.run

    def boom(*a, **k):
        if "utility-slack-send" not in str(a[0]):
            return real(*a, **k)
        n.append(1)
        raise subprocess.TimeoutExpired(a[0], 1)

    monkeypatch.setattr(act_mod.subprocess, "run", boom)
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["error"] == "timeout" and len(n) == 1


# AC-6
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_unattended_appends_pending_task_no_call(act, slack, avault, fake_log, answer):
    code, out, _ = act("run", f"--intention={itn(text='ping  team')}", f"--confirmed={answer}", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "pending" and calls(fake_log) == []
    tasks = (avault / "journey/tasks.md").read_text()
    assert "- [ ] pending confirmation: slack:default send — #general ping team" in tasks
    act("run", f"--intention={itn(text='ping  team')}", "--confirmed=yes", env={"GILBERTO_UNATTENDED": "1"})
    assert tasks.count("pending confirmation") == 1 == (avault / "journey/tasks.md").read_text().count("pending confirmation")
    assert not (avault / DAY).exists()


# AC-7
def test_idempotent_rerun(act, slack, fake_log):
    act("run", f"--intention={itn()}", "--confirmed=yes")
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes")
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1


# AC-8
@pytest.mark.parametrize(
    "kw",
    [{"channel": ""}, {"channel": None}, {"text": ""}, {"text": None}, {"text": "x" * 40001}, {"channel": 5}, {"thread": ""}, {"thread": 5}],
)
@pytest.mark.parametrize("cmd", [["plan"], ["run", "--confirmed=yes"]])
def test_invalid_send_params(act, slack, avault, fake_log, tree, kw, cmd):
    before = tree(avault)
    code, out, _ = act(cmd[0], f"--intention={itn(**kw)}", *cmd[1:])
    assert code == 1 and out["errors"][0]["code"] == "INVALID_INTENTION"
    assert calls(fake_log) == [] and tree(avault) == before


def test_text_at_limit_ok(act, slack):
    code, _, _ = act("plan", f"--intention={itn(text='x' * 40000)}")
    assert code == 0


def test_utility_missing(act, avault):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes")
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_NOT_FOUND"


# AC-7 unattended re-run of an already-traced id
def test_unattended_rerun_of_traced_id_skipped(act, slack, avault, fake_log):
    act("run", f"--intention={itn()}", "--confirmed=yes")
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1
    assert not (avault / "journey/tasks.md").exists()


# control: untraced id unattended stays pending
def test_unattended_untraced_id_still_pending(act, slack, avault, fake_log):
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=yes", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "pending" and calls(fake_log) == []
    assert (avault / "journey/tasks.md").exists()


# traced id re-run unattended with --confirmed=no is skipped too
def test_unattended_rerun_of_traced_id_confirmed_no_skipped(act, slack, avault, fake_log):
    act("run", f"--intention={itn()}", "--confirmed=yes")
    code, out, _ = act("run", f"--intention={itn()}", "--confirmed=no", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "skipped" and len(calls(fake_log)) == 1
    assert not (avault / "journey/tasks.md").exists()
