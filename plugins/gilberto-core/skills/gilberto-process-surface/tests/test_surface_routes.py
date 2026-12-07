import pytest
from surface_helpers import SKILL, playbook, put  # noqa: F401

SUM = "gilberto-capability-intelligence-summarize"
HEAD = "| Plugin | Version | Installed | Enabled | Routes |\n| --- | --- | --- | --- | --- |\n"


def registry(root, *rows):
    put(root, "anatomy/plugins.md", HEAD + "".join(f"| {r} |\n" for r in rows))


@pytest.fixture
def full(svault):
    for ev in ("pre-meeting", "weekly", "on-demand"):
        playbook(svault, event=ev)
    return svault


ALL = (
    ("morning-briefing",),
    ("weekly",),
    ("pre-meeting", "--meeting=m"),
    ("on-demand", "--query=q"),
)


@pytest.mark.parametrize("a", ALL)
def test_ac5_enabled_route_present_every_archetype(surface, full, a):
    registry(full, "acme | 1.0.0 | 2026-07-01 | yes | surface=acme-surface")
    out = surface("plan", "--date=2026-07-10", f"--archetype={a[0]}", *a[1:])[1]
    assert out["routes"] == [{"plugin": "acme", "skill": "acme-surface"}]


def test_disabled_route_absent(surface, full):
    registry(full, "acme | 1.0.0 | 2026-07-01 | no | surface=acme-surface")
    assert surface("plan")[1]["routes"] == []


def test_other_process_route_ignored(surface, full):
    registry(full, "acme | 1.0.0 | 2026-07-01 | yes | next=acme-next")
    assert surface("plan")[1]["routes"] == []


def test_routes_in_byte_order_by_plugin(surface, full):
    registry(
        full,
        "zeta | 1 | d | yes | surface=z-surface",
        "Beta | 1 | d | yes | surface=b-surface",
        "alpha | 1 | d | yes | surface=a-surface",
    )
    assert [r["plugin"] for r in surface("plan")[1]["routes"]] == ["Beta", "alpha", "zeta"]


def test_missing_registry_empty(surface, full):
    assert surface("plan")[1]["routes"] == []


def test_malformed_registry_fails_closed_before_output(surface, full, capsys):
    registry(full, "acme | 1 | d | yes | surface=BAD SKILL")
    code, out, _ = surface("plan")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_REGISTRY" and "routes" not in out


@pytest.mark.parametrize("a", ALL[1:])
def test_malformed_registry_every_archetype(surface, full, a):
    registry(full, "acme | 1 | d | yes | bogus=x")
    code, out, _ = surface("plan", f"--archetype={a[0]}", *a[1:])
    assert code == 1 and out["errors"][0]["code"] == "INVALID_REGISTRY"


def test_route_equal_to_core_step_deduped(surface, full):
    registry(full, f"acme | 1 | d | yes | surface={SUM}", "beta | 1 | d | yes | surface=beta-surface")
    assert surface("plan")[1]["routes"] == [{"plugin": "beta", "skill": "beta-surface"}]


def test_route_equal_to_contributor_step_deduped(surface, full):
    playbook(full, "acme", ("acme-x-summarize",), event="weekly")
    registry(full, "acme | 1 | d | yes | surface=acme-x-summarize")
    assert surface("plan", "--archetype=weekly")[1]["routes"] == []


def test_skipped_morning_has_no_routes(surface, full):
    from surface_helpers import END, NOTE, START, note_rel

    registry(full, "acme | 1 | d | yes | surface=acme-surface")
    put(full, note_rel(), NOTE + f"\n## Briefing\n\n{START}\nhello\n{END}\n")
    out = surface("plan", "--date=2026-07-10")[1]
    assert out["status"] == "skipped (idempotent)" and out["routes"] == [] and out["steps"] == []
