import json

from distill_helpers import DAY, GOLDEN


def test_scan_is_summarize_select_for_day(run):
    code, out, data = run("scan", f"--date={DAY}")
    assert code == 0 and data == GOLDEN
    assert list(data) == ["status", "window", "topics", "skipped", "errors"]


def test_scan_default_date_is_today(run):
    import datetime

    today = datetime.date.today().isoformat()
    _, _, data = run("scan")
    assert data["window"] == {"since": today, "until": today}


def test_scan_empty_day(run):
    code, _, data = run("scan", f"--date={DAY}", FAKE_TOPICS="[]")
    assert code == 0 and data["topics"] == []


def test_scan_bad_date_or_flag(run):
    for argv in (["scan", "--date=2026-13-40"], ["scan", "--date=nope"]):
        code, _, data = run(*argv)
        assert code == 1 and data["errors"][0]["code"] == "INVALID_ARGS"


def test_scan_propagates_error_and_exit(run):
    code, _, data = run("scan", f"--date={DAY}", FAKE_EXIT="1")
    assert code == 1 and data["errors"][0]["code"] == "BOOM"
