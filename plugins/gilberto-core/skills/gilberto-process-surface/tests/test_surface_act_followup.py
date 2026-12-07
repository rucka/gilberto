import re

from surface_helpers import SKILL

MD = (SKILL / "SKILL.md").read_text()
SCRIPT = (SKILL / "script.py").read_text()
OFFER = "Want to act on this? Tell me the action and I'll hand it to `/gilberto-process-act`."


def section(title_prefix):
    m = re.search(rf"^## {re.escape(title_prefix)}.*?(?=^## |\Z)", MD, re.S | re.M)
    assert m, f"section missing: {title_prefix}"
    return m.group(0)


def steps(body):
    return re.findall(r"^\d+\. (.*)$", body, re.M)


INTERACTIVE = section("Run: `weekly`, `pre-meeting`, `on-demand`")
FOLLOWUP = section("ACT follow-up")


def test_interactive_archetypes_end_with_act_followup_step():
    items = steps(INTERACTIVE)
    compose = next(i for i, s in enumerate(items) if "Compose ONE" in s)
    last = items[-1]
    assert len(items) - 1 > compose
    assert last.startswith("ACT follow-up") and "## ACT follow-up" in last


def test_offer_is_one_line_naming_act():
    assert f"end with exactly one line: \"{OFFER}\"" in FOLLOWUP
    assert "after the narrative, never inside it; the narrative stays unchanged" in FOLLOWUP


def test_user_stated_action_hands_over_to_act():
    assert "The user states an action ⇒ build the intention from their words and hand over to `/gilberto-process-act` (its `plan`, the explicit `yes`, `run`)" in FOLLOWUP
    assert "never propose an intention yourself" in FOLLOWUP
    assert "never dispatch a utility, never write `## Actions`" in FOLLOWUP


def test_ignored_or_declined_offer_runs_nothing():
    assert "Ignored or declined ⇒ nothing runs, nothing is written." in FOLLOWUP


def test_empty_narrative_and_errors_get_no_offer():
    for marker in ("`_nothing new_`", "`_nothing on <query>_`", "error exit"):
        assert marker in FOLLOWUP
    assert "No offer when" in FOLLOWUP


def test_act_missing_omits_offer_silently():
    assert "`gilberto-process-act` not installed ⇒ omit the offer silently" in FOLLOWUP


def test_unattended_never_offers():
    assert "Interactive runs only" in FOLLOWUP
    for sig in ("`GILBERTO_HOOK=1`", "`XPC_SERVICE_NAME=com.foomakers.gilberto.morning-briefing`", "`GILBERTO_UNATTENDED=1`"):
        assert sig in FOLLOWUP
    morning = section("Run: `morning-briefing`")
    assert "No ACT follow-up: unattended, never ask." in morning
    assert "ACT follow-up" not in "".join(steps(morning))


def test_confirmation_stays_with_act():
    assert "no confirmation bypass" in FOLLOWUP


def test_script_untouched_by_followup():
    for word in ("gilberto-process-act", "follow-up", "ACT"):
        assert word not in SCRIPT
