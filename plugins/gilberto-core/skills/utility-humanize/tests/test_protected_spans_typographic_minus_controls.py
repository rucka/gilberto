import pytest


@pytest.mark.parametrize(
    "text,spans",
    [
        ("Pages 3-5", ["3-5"]),
        ("Pages 3–5", ["3", "5"]),
        ("Pages 3−5", ["3", "5"]),
        ("Due 2026-12-03", ["2026-12-03"]),
        ("-5 delta", ["-5"]),
        ("+5 growth", ["+5"]),
        ("wait – 5 items", ["5"]),
        ("wait − 5 items", ["5"]),
        ("mail a–5@x.com now", ["5"]),
    ],
)
def test_extract_controls_unchanged(run, text, spans):
    code, out, _ = run("extract", f"--text={text}")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == spans


@pytest.mark.parametrize("sign", ["−", "–"])
def test_preserved_typographic_minus_ok(run, sign):
    code, out, _ = run("verify", f"--text=Revenue {sign}5%", f"--polished=Revenue is {sign}5%.")
    assert code == 0
    assert out["status"] == "ok"
