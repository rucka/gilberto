import runpy
from datetime import date
from pathlib import Path

import pytest

DOMAIN = "sc-domain:example.org"
PREFIX = "https://blog.example.org/news/"
WEEK = "2025-03-06|2025-03-12"  # Pacific spring transition
ROW = {"keys": ["2025-03-06"], "clicks": 0.0, "impressions": 17.0}


@pytest.fixture(scope="module")
def reader():
    return runpy.run_path(str(Path(__file__).parents[1] / "script.py"))


@pytest.mark.parametrize("site", [DOMAIN, PREFIX])
def test_sparse_week_and_zero_clicks(reader, site):
    week = reader["parse_source"](f"{site}|{WEEK}")
    data = {"rows": [ROW, dict(ROW, keys=["2025-03-12"], impressions=4)]}
    item, = reader["digest"](week, "work", data)
    from _lib import frontmatter

    meta, text = frontmatter.parse(item["markdown"])
    assert meta["type"] == "intelligence-source"
    assert date.fromisoformat(meta["created"])
    assert site in meta["source"]
    assert meta["source_profile"] == "search-console:work"
    for field in (site, "2025-03-06", "2025-03-12", "Web", "Clicks: 0", "Impressions: 21"):
        assert field in text


def test_snapshot_identity_excludes_counts(reader):
    def item(site=DOMAIN, dates=WEEK, profile="work", clicks=3):
        start = dates.split("|")[0]
        week = reader["parse_source"](f"{site}|{dates}")
        data = {"rows": [dict(ROW, clicks=clicks, keys=[start])]}
        return reader["digest"](week, profile, data)[0]["id"]

    assert item() == item(clicks=8)
    assert len({item(), item(profile="home"), item(site=PREFIX), item(dates="2025-03-13|2025-03-19")}) == 4


@pytest.mark.parametrize("value", [
    "", DOMAIN, "example.org", "sc-domain:bad..org", "sc-domain:-bad.org", "sc-domain:example.org/path",
    "ftp://example.org/", "https:///path", "https://user:password@example.org/", "https://bad host/",
    "https://example.org:90000/", "https://example.org/?token=x", "https://example.org/#x",
    "https://example.org/\n", "https://example.org/|extra",
])
def test_bad_properties(reader, value):
    with pytest.raises(reader["ConnectorError"], match="provider"):
        reader["parse_source"](f"{value}|{WEEK}" if value != DOMAIN else value)


@pytest.mark.parametrize("dates", [
    "2025-03-06", "2025-03-06|2025-03-11", "2025-03-06|2025-03-13", "2025-03-12|2025-03-06",
    "2025-02-29|2025-03-07", "20250306|20250312", "9999-12-25|9999-12-31",
])
def test_bad_dates(reader, dates):
    with pytest.raises(reader["ConnectorError"], match="provider"):
        reader["parse_source"](f"{DOMAIN}|{dates}")


@pytest.mark.parametrize("data", [
    {}, {"rows": []}, {"metadata": {"firstIncompleteDate": "2025-03-12"}, "rows": [ROW]},
])
def test_no_snapshot(reader, data):
    week = reader["parse_source"](f"{DOMAIN}|{WEEK}")
    assert reader["digest"](week, "work", data) == []


@pytest.mark.parametrize("data", [
    None, {"rows": None}, {"rows": [ROW, ROW]}, {"rows": [{}]}, {"rows": [dict(ROW, keys=["2025-03-13"])]},
    {"rows": [dict(ROW, clicks=True)]}, {"rows": [dict(ROW, clicks=-1)]},
    {"rows": [dict(ROW, impressions=1.5)]}, {"rows": [dict(ROW, impressions="17")]},
    {"metadata": {"firstIncompleteDate": "bad"}, "rows": [ROW]}, {"metadata": None, "rows": [ROW]},
    {"responseAggregationType": "byPage", "rows": [ROW]}, {"error": {"message": "secret"}},
])
def test_reject_malformed_results(reader, data):
    week = reader["parse_source"](f"{DOMAIN}|{WEEK}")
    with pytest.raises(reader["ConnectorError"], match="provider"):
        reader["digest"](week, "work", data)
