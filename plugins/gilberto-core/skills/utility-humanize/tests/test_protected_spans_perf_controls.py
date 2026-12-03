import pytest


@pytest.mark.parametrize(
    "text,spans",
    [
        ("mail bob@x.com now", []),
        ("mail 42@x.com now", ["42"]),
        ("Q3 revenue", ["Q3"]),
        ("python3 ok", ["python3"]),
        ("iOS17 ok", ["iOS17"]),
        ("mail a@7up.com now", ["7"]),
        ("mail a.5@x.com now", ["5"]),
        ("mail dev2@x7.com now", []),
        ("Pages 3-5", ["3-5"]),
        ("Revenue -5%", ["-5"]),
    ],
)
def test_extract_semantics_unchanged(run, text, spans):
    code, out, _ = run("extract", f"--text={text}")
    assert code == 0
    assert [p["text"] for p in out["protected"]] == spans

