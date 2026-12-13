import pytest


def verify(run, text, polished):
    return run("verify", f"--text={text}", f"--polished={polished}")


@pytest.mark.parametrize(
    "text,spans",
    [
        ("Pages 3-5", ["3-5"]),
        ("Due 2026-12-03", ["2026-12-03"]),
        ("mail bob42@x7.com now", []),
        ("mail dev2@x7.com now", []),
        ("mail john.a2.b@x.com now", []),
        ("mail a@mail.x7.com now", []),
        ("mail a@my-site2.com now", []),
        ("mail a+b3@x.com now", []),
        ("mail a-b3@x.com now", []),
        ("mail 42@x.com now", ["42"]),
        ("mail a@123.com now", ["123"]),
        ("mail a+5@x.com now", ["5"]),
        ("mail a.5@x.com now", ["5"]),
        ("mail a-5@x.com now", ["5"]),
        ("mail a@7up.com now", ["7"]),
        ("COVID-19 cases", ["19"]),
        ("Top-10 list", ["10"]),
        ("Windows-11", ["11"]),
    ],
)
def test_extract_controls_unchanged(run, text, spans):
    code, out, _ = run("extract", f"--text={text}")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == spans


@pytest.mark.parametrize(
    "text,polished",
    [
        ("Q3 revenue", "revenue for Q3 grew"),
        ("Revenue -5% vs last week", "Down -5% vs last week"),
        ("Pages 3-5", "see Pages 3-5 now"),
    ],
)
def test_preserved_ok(run, text, polished):
    code, out, _ = verify(run, text, polished)
    assert code == 0 and out["status"] == "ok"


def test_hyphen_compound_digits_still_protected(run):
    code, out, _ = verify(run, "COVID-19 cases", "COVID-20 cases")
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == ["19"]
