import pytest


def verify(run, text, polished):
    return run("verify", f"--text={text}", f"--polished={polished}")


@pytest.mark.parametrize(
    "text,polished,missing",
    [
        ("Finished 3 reviews on 2026-12-03", "I finished 5 reviews on 2026-12-03.", ["3"]),
        ("42", "425", ["42"]),
        ("https://a.com", "https://a.com/evil", ["https://a.com"]),
        ("@bob", "@bobby", ["@bob"]),
        ("Due 03/12/2026", "Due 103/12/2026", ["03/12/2026"]),
        ("Due 2026-12-03", "Due 2026-12-031", ["2026-12-03"]),
        ("see [[a]] now", "see [[[a]]] now", ["[[a]]"]),
        ("run `x` now", "run ```x``` now", ["`x`"]),
    ],
)
def test_altered_span_lost(run, text, polished, missing):
    code, out, _ = verify(run, text, polished)
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == missing


def test_version_extract_covers_whole(run):
    code, out, _ = run("extract", "--text=upgrade to v2.0")
    assert code == 0
    assert any("2.0" in p["text"] for p in out["protected"])


def test_dotted_version_change_lost(run):
    code, out, _ = verify(run, "upgrade to v2.0", "upgrade to v3.0")
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"


def test_version_change_lost(run):
    code, out, _ = verify(run, "upgrade to v2", "upgrade to v3")
    assert code == 1
    assert out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == ["v2"]
