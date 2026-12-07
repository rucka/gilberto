import json
from pathlib import Path

import pytest
from act_helpers import DAY, intention, put

PREFS = "anatomy/preferences.md"


def prefs(root, body):
    put(root, PREFS, body if isinstance(body, bytes) else "---\ntype: anatomy-preferences\n---\n\n# Preferences\n\n" + body)


def calls(fake_log):
    return fake_log.read_text().splitlines() if fake_log.exists() else []


def trace(avault):
    return (avault / DAY).read_text()


def required(act, avault, fake_log, tree, **kw):
    before = tree(avault)
    code, out, err = act("run", f"--intention={intention(**kw)}")
    assert code == 1 and out["errors"][0]["code"] == "CONFIRMATION_REQUIRED"
    assert calls(fake_log) == [] and tree(avault) == before
    return err


def test_real_seed_has_no_invalid_rules(act, avault):
    seed = Path(__file__).resolve().parents[5] / "packages/vault-bootstrap/seed/anatomy/preferences.md"
    put(avault, PREFS, seed.read_bytes())
    code, _, err = act("plan", f"--intention={intention()}")
    assert code == 0 and "invalid act rule" not in err


# AC-1
@pytest.mark.parametrize(
    "body,act_name,src",
    [
        ("## Soglie\n\n- act-auto-confirm: utility-fake\n", "fetch feed", "soglie"),
        ("## Soglie\n\n- act-auto-confirm: utility-fake/fetch\n", "fetch", "soglie"),
        ("## Thresholds\n\n- `act-auto-confirm: utility-fake` — low-risk fetch\n", "fetch feed", "thresholds"),
        ("## Soglie\r\n\r\n   * act-auto-confirm:   utility-fake  \r\n", "fetch feed", "soglie"),
    ],
)
def test_soglie_rule_auto_executes(act, avault, fake_log, body, act_name, src):
    prefs(avault, body)
    code, out, _ = act("run", f"--intention={intention(action=act_name)}")
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 1
    assert f"- 10:15 {act_name} — executed — utility-fake — auto: {src} <!-- id:i-1 -->" in trace(avault)


# AC-2
@pytest.mark.parametrize("sel,act_name", [("act:utility-fake", "fetch feed"), ("act:utility-fake/fetch", "fetch"), ("`act:utility-fake` — quiet", "x")])
def test_silence_rule_auto_executes(act, avault, fake_log, sel, act_name):
    prefs(avault, f"## Silence\n\n- evolve-reject: topic:x\n- {sel}\n")
    code, out, _ = act("run", f"--intention={intention(action=act_name)}")
    assert code == 0 and out["status"] == "ok" and len(calls(fake_log)) == 1
    assert f"— executed — utility-fake — auto: silence <!-- id:i-1 -->" in trace(avault)


# AC-3
@pytest.mark.parametrize(
    "body",
    [
        "## Soglie\n\n- act-auto-confirm: utility-other\n",
        "## Soglie\n\n- act-auto-confirm: utility-fake/other\n",
        "## Silence\n\n- act:utility-fake/draft\n- evolve-reject: act:utility-fake\n",
        "## Cadenze\n\n- act-auto-confirm: utility-fake\n",
        "## Cadences\n\n- act:utility-fake\n",
        "- act-auto-confirm: utility-fake\n",
        "## Soglie\n\n- act-auto-confirm: utility-fake-x\n- act-auto-confirm: utility-fak\n",
    ],
)
def test_no_matching_rule_requires_confirmation(act, avault, fake_log, tree, body):
    prefs(avault, body)
    required(act, avault, fake_log, tree, action="fetch")


def test_rule_action_exact_not_prefix(act, avault, fake_log, tree):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-fake/fetch\n")
    required(act, avault, fake_log, tree, action="fetch feed")


# AC-4
@pytest.mark.parametrize("answer", ["no", "", "YES", "y"])
def test_explicit_answer_wins_over_rule(act, avault, fake_log, answer):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-fake\n")
    code, out, _ = act("run", f"--intention={intention()}", f"--confirmed={answer}")
    assert code == 0 and out["status"] == "declined" and calls(fake_log) == []
    t = trace(avault)
    assert "— declined — utility-fake <!-- id:i-1 -->" in t and "auto" not in t


def test_explicit_yes_not_marked_auto(act, avault, fake_log):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-fake\n")
    code, out, _ = act("run", f"--intention={intention()}", "--confirmed=yes")
    assert code == 0 and out["status"] == "ok"
    assert "— executed — utility-fake <!-- id:i-1 -->" in trace(avault)


# AC-5
def test_missing_prefs_requires_confirmation_with_warning(act, avault, fake_log, tree):
    err = required(act, avault, fake_log, tree)
    assert "preferences" in err


def test_non_utf8_prefs_requires_confirmation_with_warning(act, avault, fake_log, tree):
    prefs(avault, b"## Soglie\n\n- act-auto-confirm: utility-fake \xff\xfe\n")
    err = required(act, avault, fake_log, tree)
    assert "preferences" in err


@pytest.mark.parametrize(
    "line",
    [
        "- act-auto-confirm:",
        "- act-auto-confirm: utility-*",
        "- act-auto-confirm: utility-fake/*",
        "- act-auto-confirm: utility-fa?e",
        "- act-auto-confirm: Utility-Fake",
        "- act-auto-confirm: fake",
        "- act-auto-confirm: utility-fake/",
        "- act-auto-confirm: utility-fake/a/b",
        "- act-auto-confirm: utility-fake extra",
        "- act:",
        "- act:utility-*",
        "- act:../utility-fake",
    ],
)
def test_invalid_rule_ignored_with_warning(act, avault, fake_log, tree, line):
    section = "Silence" if line.startswith("- act:") else "Soglie"
    prefs(avault, f"## {section}\n\n{line}\n")
    err = required(act, avault, fake_log, tree)
    assert "invalid" in err and "ignored" in err


def test_invalid_rule_does_not_block_valid_one(act, avault, fake_log):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-*\n- act-auto-confirm: utility-fake\n")
    code, out, err = act("run", f"--intention={intention()}")
    assert code == 0 and out["status"] == "ok" and "invalid" in err


# AC-6
def test_plan_auto_reports_matched_rule(act, avault, fake_log, tree):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-fake/fetch\n\n## Silence\n\n- act:utility-fake\n")
    before = tree(avault)
    code, out, _ = act("plan", f"--intention={intention(action='fetch')}")
    assert code == 0 and out["plan"]["confirmation"] == "auto" and out["plan"]["rule"] == "soglie: utility-fake/fetch"
    assert calls(fake_log) == [] and tree(avault) == before


def test_plan_duplicate_rules_first_match_reported(act, avault):
    prefs(avault, "## Silence\n\n- act:utility-fake\n\n## Soglie\n\n- act-auto-confirm: utility-fake\n- act-auto-confirm: utility-fake\n")
    code, out, _ = act("plan", f"--intention={intention()}")
    assert out["plan"]["confirmation"] == "auto" and out["plan"]["rule"] == "silence: utility-fake"


def test_plan_required_without_rule(act, avault):
    code, out, _ = act("plan", f"--intention={intention()}")
    assert code == 0 and out["plan"]["confirmation"] == "required" and "rule" not in out["plan"]


# AC-7
SLACK = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({"items": [{"ts": "1.2"}]}))
"""


def test_unattended_guard_wins_over_rule(act, avault, uskills, fake_log):
    d = uskills / "utility-slack-send"
    d.mkdir()
    (d / "script.py").write_text(SLACK)
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-slack-send/send\n")
    itn = json.dumps({"id": "s-1", "action": "send", "utility": "utility-slack-send", "params": {"channel": "#g", "text": "hi"}})
    code, out, _ = act("run", f"--intention={itn}", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 0 and out["status"] == "pending" and calls(fake_log) == []
    assert "pending confirmation" in (avault / "journey/tasks.md").read_text()
    assert not (avault / DAY).exists()


# AC-8
def test_auto_confirmed_failure_traced_failed(act, avault, fake_log):
    prefs(avault, "## Silence\n\n- act:utility-fake\n")
    code, out, _ = act("run", f"--intention={intention(params={'errors': True})}")
    assert code == 1 and out["errors"][0]["code"] == "UTILITY_FAILED"
    assert "— failed — utility-fake — error: provider — auto: silence <!-- id:i-1 -->" in trace(avault)


def test_auto_rerun_idempotent(act, avault, fake_log):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-fake\n")
    act("run", f"--intention={intention()}")
    code, out, _ = act("run", f"--intention={intention()}")
    assert code == 0 and out["skipped"] and len(calls(fake_log)) == 1


def test_trace_has_no_params_or_rule_text(act, avault):
    prefs(avault, "## Soglie\n\n- act-auto-confirm: utility-fake\n")
    act("run", f"--intention={intention()}")
    t = trace(avault)
    assert "x.test" not in t and "act-auto-confirm" not in t
