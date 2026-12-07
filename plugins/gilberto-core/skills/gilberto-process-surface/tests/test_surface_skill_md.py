import re

from surface_helpers import SKILL

MD = (SKILL / "SKILL.md").read_text()
ROUTE_MORNING = "/<skill> morning-briefing --date=<date> --since=<since> --until=<until>"
ROUTE_OTHER = "/<skill> <archetype> --date=<date> --since=<since> --until=<until>"
STEP = "run `<skill> --since=<since> --until=<until>`"


def section(title_prefix):
    m = re.search(rf"^## {re.escape(title_prefix)}.*?(?=^## |\Z)", MD, re.S | re.M)
    assert m, f"section missing: {title_prefix}"
    return m.group(0)


def steps(body):
    return re.findall(r"^\d+\. (.*)$", body, re.M)


def route_after_core(body, route):
    items = steps(body)
    core = [i for i, s in enumerate(items) if "For each step" in s]
    rt = [i for i, s in enumerate(items) if "For each route" in s]
    assert core and rt and core[0] < rt[0]
    assert route in items[rt[0]]
    assert "_<skill> unavailable_" in items[rt[0]]
    assert "after the core parts" in items[rt[0]]
    compose = [i for i, s in enumerate(items) if "Compose ONE" in s]
    assert compose and rt[0] < compose[0]


def test_morning_routes_after_core_steps():
    body = section("Run: `morning-briefing`")
    route_after_core(body, ROUTE_MORNING)
    assert STEP in body or "with `--since=<since> --until=<until>`" in body
    assert "_<skill> unavailable_" in body


def test_other_archetypes_route_after_core_steps():
    body = section("Run: `weekly`, `pre-meeting`, `on-demand`")
    route_after_core(body, ROUTE_OTHER)
    assert "plus `--query=<query>` when `query` is not null" in body


def test_other_archetypes_core_step_unavailable_marker():
    body = section("Run: `weekly`, `pre-meeting`, `on-demand`")
    core = next(s for s in steps(body) if "For each step" in s)
    assert STEP in core and "_<skill> unavailable_" in core


def test_other_archetypes_never_write_vault():
    body = section("Run: `weekly`, `pre-meeting`, `on-demand`")
    assert "Never create or edit the day note, never call `write`" in body
    assert "return it to the user (do not write it anywhere)" in body
    assert "no idempotent skip" in body


def test_on_demand_pre_meeting_nothing_relevant_marker():
    body = section("Run: `weekly`, `pre-meeting`, `on-demand`")
    assert "`pre-meeting` / `on-demand`" in body
    assert "nothing relevant ⇒ `_nothing on <query>_`" in body
    assert "`weekly`: every part, all empty ⇒ `_nothing new_`" in body


def test_write_is_morning_only():
    assert "## `write` (`morning-briefing` only)" in MD
    assert "`python3 script.py write" not in section("Run: `weekly`, `pre-meeting`, `on-demand`")
