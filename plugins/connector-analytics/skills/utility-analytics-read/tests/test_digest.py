import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

URL = "https://eu.posthog.com/project/42/insights/123?date_from=2026-03-23&date_to=2026-03-29"
QUERY = {
    "kind": "TrendsQuery",
    "series": [
        {"kind": "EventsNode", "event": "order", "custom_name": "Sales"},
        {"kind": "EventsNode", "event": "Refunds"},
    ],
}
ROWS = [
    {"label": "order", "custom_name": "Sales", "aggregated_value": 12.5, "count": 0},
    {"label": "Refunds", "count": 0},
]


@pytest.fixture
def digest(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("analytics", Path(__file__).parents[1] / "script.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def invoke(rows=ROWS, query=QUERY, url=URL, profile="work", error=False, **changes):
        def read(root, url_arg, profile_arg):
            assert (Path(root), url_arg, profile_arg) == (tmp_path, url, profile)
            return {
                "id": int(url.split("/insights/")[1].split("?")[0]), "short_id": "AbC123xy",
                "query": {"kind": "InsightVizNode", "source": query}, "result": rows, **changes,
            }

        monkeypatch.setattr(mod, "read_insight", read)
        argv = [f"--url={url}", f"--profile={profile}"]
        status = mod.connector.run_utility(mod._run, argv, {"GILBERTO_ROOT": str(tmp_path)})
        payload = json.loads(capsys.readouterr().out)
        if error:
            assert status == 1 and set(payload) == {"errors"}
            assert payload["errors"][0]["code"] == "provider"
        else:
            assert status == 0
            return payload["items"]

    return invoke


def test_weekly_digest(digest):
    units = {"aggregationAxisPrefix": "€", "aggregationAxisPostfix": " net"}
    item, = digest(query={**QUERY, "trendsFilter": units})
    assert set(item) == {"id", "markdown"}
    from _lib import frontmatter

    metadata, body = frontmatter.parse(item["markdown"])
    assert metadata == {
        "type": "intelligence-source", "created": date.today().isoformat(),
        "source": URL, "source_profile": "analytics:work",
    }
    assert body == """# PostHog weekly KPIs

Project: 42
Report: <https://eu.posthog.com/project/42/insights/AbC123xy>
Week: 2026-03-23 to 2026-03-29 (inclusive)

- Sales: €12.5 net
- Refunds: €0 net
"""


@pytest.mark.parametrize("axis,value,expected", [
    ("percentage", 12.5, "12.5%"), ("percentage_scaled", 0.125, "12.5%"),
    ("duration", 12, "12 s"), ("duration_ms", 12, "12 ms"),
])
def test_axis_units(digest, axis, value, expected):
    query = {**QUERY, "trendsFilter": {"aggregationAxisFormat": axis}}
    item, = digest([{**ROWS[0], "aggregated_value": value}, ROWS[1]], query)
    assert f"- Sales: {expected}\n" in item["markdown"]


def test_series_units_and_zero_aggregate(digest):
    item, = digest([{**ROWS[0], "unit": "EUR"}, {**ROWS[1], "aggregated_value": 0, "count": 9}])
    assert "- Sales: 12.5 EUR\n- Refunds: 0\n" in item["markdown"]


def test_identity_tracks_source_and_week_only(digest):
    def identity(**kwargs):
        item, = digest(**kwargs)
        return item["id"]

    initial = identity()
    assert initial and initial == identity(rows=[ROWS[0], {"label": "Refunds", "count": 1}])
    assert len({
        initial, identity(profile="home"), identity(url=URL.replace("/42/", "/43/")),
        identity(url=URL.replace("/123?", "/124?")),
        identity(url=URL.replace("03-23", "03-30").replace("03-29", "04-05")),
    }) == 5


def test_empty_week_has_no_items(digest):
    assert digest([]) == []


@pytest.mark.parametrize("rows", [
    None, {}, ROWS[:1], [ROWS[0], None], [ROWS[0], {"label": "Refunds"}],
    [ROWS[0], {"label": "  ", "count": 1}], [ROWS[0], {"count": 0}],
    *[[ROWS[0], {**ROWS[1], "aggregated_value": v}] for v in (None, True, "4", float("nan"), float("inf"))],
])
def test_bad_or_partial_result_fails_atomically(digest, rows):
    digest(rows, error=True)


@pytest.mark.parametrize("query", [
    {"kind": "FunnelsQuery"}, {"compareFilter": {"compare": True}},
    {"breakdownFilter": {"breakdown": "country"}},
])
def test_unsupported_report(digest, query):
    digest(query={**QUERY, **query}, error=True)


def test_report_link_must_identify_one_insight(digest):
    digest(short_id="../other", error=True)
