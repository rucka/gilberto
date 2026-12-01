import json

from distill_helpers import DAY, GOLDEN


def test_scan_is_summarize_select_for_day(drun):
    code, out, data = drun("scan", f"--date={DAY}")
    assert code == 0 and data == GOLDEN
    assert list(data) == ["status", "window", "topics", "skipped", "errors"]


def test_scan_default_date_is_today(drun):
    import datetime

    today = datetime.date.today().isoformat()
    _, _, data = drun("scan")
    assert data["window"] == {"since": today, "until": today}


def test_scan_empty_day(drun):
    code, _, data = drun("scan", f"--date={DAY}", FAKE_TOPICS="[]")
    assert code == 0 and data["topics"] == []


def test_scan_bad_date_or_flag(drun):
    for argv in (["scan", "--date=2026-13-40"], ["scan", "--date=nope"]):
        code, _, data = drun(*argv)
        assert code == 1 and data["errors"][0]["code"] == "INVALID_ARGS"


def test_scan_propagates_error_and_exit(drun):
    code, _, data = drun("scan", f"--date={DAY}", FAKE_EXIT="1")
    assert code == 1 and data["errors"][0]["code"] == "BOOM"
