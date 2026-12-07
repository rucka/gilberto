import pytest


def verify(run, text, polished):
    return run("verify", f"--text={text}", f"--polished={polished}")


@pytest.mark.parametrize(
    "text,polished",
    [
        ("Q3 revenue", "Q4 revenue"),
        ("python3", "python4"),
        ("iOS17", "iOS18"),
        ("V2 ready", "V3 ready"),
    ],
)
def test_letter_glued_digits_change_lost(run, text, polished):
    code, out, _ = verify(run, text, polished)
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"]


@pytest.mark.parametrize(
    "text,polished",
    [
        ("Revenue -5% vs last week", "Revenue is 5% vs last week."),
        ("-5 delta", "5 delta"),
    ],
)
def test_dropped_sign_lost(run, text, polished):
    code, out, _ = verify(run, text, polished)
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == ["-5"]


def test_dropped_plus_sign_lost(run):
    code, out, _ = verify(run, "+5% growth", "5% growth")
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == ["+5"]


def test_plus_signed_number_is_one_span(run):
    code, out, _ = run("extract", "--text=+5% growth")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == ["+5"]


def test_signed_number_is_one_span(run):
    code, out, _ = run("extract", "--text=-5 delta")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == ["-5"]


def test_sign_after_punctuation_is_one_span(run):
    code, out, _ = run("extract", "--text=(-5%) drop")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == ["-5"]


def test_sign_after_punctuation_dropped_lost(run):
    code, out, _ = verify(run, "(-5%) drop", "(5%) drop")
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == ["-5"]
