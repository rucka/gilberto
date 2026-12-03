import pytest


def verify(run, text, polished):
    return run("verify", f"--text={text}", f"--polished={polished}")


@pytest.mark.parametrize("sign", ["−", "–"])
@pytest.mark.parametrize(
    "text,polished",
    [
        ("Revenue {s}5%", "Revenue 5%"),
        ("{s}5 delta", "5 delta"),
        ("Revenue {s}5% vs last week", "Revenue is 5% vs last week."),
    ],
)
def test_dropped_typographic_minus_lost(run, sign, text, polished):
    code, out, _ = verify(run, text.format(s=sign), polished)
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == [f"{sign}5"]


@pytest.mark.parametrize("sign", ["−", "–"])
def test_typographic_minus_number_is_one_span(run, sign):
    code, out, _ = run("extract", f"--text=Revenue {sign}5% now")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == [f"{sign}5"]


@pytest.mark.parametrize("sign", ["−", "–"])
def test_typographic_minus_after_punctuation_is_one_span(run, sign):
    code, out, _ = run("extract", f"--text=({sign}5%) drop")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == [f"{sign}5"]
