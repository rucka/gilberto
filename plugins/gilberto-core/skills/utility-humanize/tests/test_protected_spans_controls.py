import pytest


def verify(run, text, polished):
    return run("verify", f"--text={text}", f"--polished={polished}")


@pytest.mark.parametrize(
    "text,polished",
    [
        ("Finished 3 reviews on 2026-12-03", "Done: 3 reviews, 2026-12-03."),
        ("ping @bob see https://a.com", "see https://a.com, thanks @bob"),
        ("7 and 7", "7, 7 again 9"),
        ("upgrade to v2.0", "now on v2.0 finally"),
        ("upgrade to v2", "now on v2 finally"),
    ],
)
def test_preserved_spans_ok(run, text, polished):
    code, out, _ = verify(run, text, polished)
    assert code == 0 and out["status"] == "ok"


def test_duplicate_span_dropped_lost(run):
    code, out, _ = verify(run, "7 and 7", "7")
    assert code == 1
    assert out["errors"][0]["missing"] == ["7"]


@pytest.mark.parametrize("text", ["mail bob42@x7.com now", "mail dev2@x7.com now"])
def test_email_digits_not_protected(run, text):
    code, out, _ = run("extract", f"--text={text}")
    assert code == 0 and out["protected"] == []
