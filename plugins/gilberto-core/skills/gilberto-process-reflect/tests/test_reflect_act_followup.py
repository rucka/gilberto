import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
MD = (SKILL / "SKILL.md").read_text()
SCRIPT = (SKILL / "script.py").read_text()
OFFER = "Want to act on this? Tell me the action and I'll hand it to `/gilberto-process-act`."


def section(title_prefix):
    m = re.search(rf"^## {re.escape(title_prefix)}.*?(?=^## |\Z)", MD, re.S | re.M)
    assert m, f"section missing: {title_prefix}"
    return m.group(0)


def steps(body):
    return re.findall(r"^\d+\. (.*)$", body, re.M)


RUN = section("Run")
FOLLOWUP = section("ACT follow-up")


def test_followup_step_after_summary_write():
    items = steps(RUN)
    write = next(i for i, s in enumerate(items) if "day write" in s)
    last = items[-1]
    assert len(items) - 1 > write
    assert last.startswith("ACT follow-up") and "## ACT follow-up" in last


def test_offer_is_same_one_line():
    assert f"end with exactly one line: \"{OFFER}\"" in FOLLOWUP
    assert "after the run report, never inside the summary; the day note stays unchanged" in FOLLOWUP


def test_user_stated_action_hands_over_to_act():
    assert "The user states an action ⇒ build the intention from their words and hand over to `/gilberto-process-act` (its `plan`, the explicit `yes`, `run`)" in FOLLOWUP
    assert "never propose an intention yourself" in FOLLOWUP
    assert "never dispatch a utility, never write `## Actions`" in FOLLOWUP


def test_ignored_or_declined_offer_runs_nothing():
    assert "Ignored or declined ⇒ nothing runs, nothing is written." in FOLLOWUP


def test_no_offer_on_empty_skipped_or_error():
    assert "No offer when" in FOLLOWUP
    for marker in ("`_no activity_`", "`skipped (idempotent)`", "`skipped (locked)`", "error"):
        assert marker in FOLLOWUP
    assert "summary `write` returned `ok`" in FOLLOWUP


def test_act_missing_omits_offer_silently():
    assert "`gilberto-process-act` not installed ⇒ omit the offer silently" in FOLLOWUP


def test_unattended_never_offers():
    assert "Manual interactive runs only" in FOLLOWUP
    for sig in ("`GILBERTO_HOOK=1`", "`XPC_SERVICE_NAME=com.foomakers.gilberto.reflect-day`", "`GILBERTO_UNATTENDED=1`"):
        assert sig in FOLLOWUP
    assert "no offer, no question" in FOLLOWUP


def test_confirmation_stays_with_act():
    assert "no confirmation bypass" in FOLLOWUP


def test_script_untouched_by_followup():
    for word in ("gilberto-process-act", "follow-up"):
        assert word not in SCRIPT
