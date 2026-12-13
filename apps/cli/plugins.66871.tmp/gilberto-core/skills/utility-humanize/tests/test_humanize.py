import pytest

SAMPLE = "Task done: see https://example.com/a?b=1, ping @gianluca, note [[projects/x|X]], run `make test` on 2026-12-03 for 42.5 items."


def spans(run, text):
    code, out, _ = run("extract", f"--text={text}")
    assert code == 0
    return [p["text"] for p in out["protected"]]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("see https://example.com/a?b=1, ok", ["https://example.com/a?b=1"]),
        ("see (https://example.com/x) ok.", ["https://example.com/x"]),
        ("link [[projects/x|X]] here", ["[[projects/x|X]]"]),
        ("ping @gianluca now", ["@gianluca"]),
        ("mail a@b.com now", []),
        ("run `make test` now", ["`make test`"]),
        ("```py\nx = 1\n```", ["```py\nx = 1\n```"]),
        ("on 2026-12-03 at 10:30 for 42.5 and 3/4/2026", ["2026-12-03", "10:30", "42.5", "3/4/2026"]),
        ("plain words only", []),
        ("`a 1 @b [[c]] http://x.io` after", ["`a 1 @b [[c]] http://x.io`"]),
        ("[[n 1]] and http://x.io/[[y]]", ["[[n 1]]", "http://x.io/[[y"]),
    ],
)
def test_extract_spans(run, text, expected):
    assert spans(run, text) == expected


def test_extract_ok_shape(run):
    code, out, _ = run("extract", f"--text={SAMPLE}")
    assert code == 0 and out["status"] == "ok" and out["text"] == SAMPLE
    assert all(SAMPLE[p["start"] : p["end"]] == p["text"] for p in out["protected"])
    assert [p["kind"] for p in out["protected"]] == ["url", "mention", "wikilink", "code", "date", "number"]


def test_extract_stdin(run):
    code, out, _ = run("extract", stdin="hi @bob 7")
    assert code == 0 and out["text"] == "hi @bob 7"


@pytest.mark.parametrize("text", ["", "   \n\t"])
def test_empty_invalid_args(run, text):
    code, out, _ = run("extract", f"--text={text}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_empty_stdin(run):
    code, out, _ = run("extract", stdin="")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_oversize(run, mod):
    code, out, _ = run("extract", "--text=" + "a" * (mod.MAX_BYTES + 1))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    code, _, _ = run("extract", "--text=" + "a" * mod.MAX_BYTES)
    assert code == 0


def test_bad_encoding_stdin(run):
    code, out, _ = run("extract", stdin=b"ok \xff\xfe bad")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING"


def test_bad_encoding_arg(run):
    code, out, _ = run("extract", "--text=ok \udcff")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING"


def test_unknown_command(run):
    code, out, _ = run("polish", "--text=x")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_tone_default_without_root(run):
    code, out, _ = run("extract", "--text=hi")
    assert code == 0 and out["tone"] == "neutral first-person" and out["tone_source"] == "default"


def test_tone_root_missing_dir(run, tmp_path):
    code, out, _ = run("extract", "--text=hi", root=tmp_path / "nope")
    assert code == 0 and out["tone_source"] == "default"


def test_tone_no_preferences(run, vault):
    code, out, _ = run("extract", "--text=hi", root=vault)
    assert code == 0 and out["tone_source"] == "default"


def test_tone_no_section(run, vault):
    (vault / "anatomy" / "preferences.md").write_text("# Prefs\n\n## Other\n\nx\n")
    code, out, _ = run("extract", "--text=hi", root=vault)
    assert code == 0 and out["tone"] == "neutral first-person"


def test_tone_present(run, vault):
    (vault / "anatomy" / "preferences.md").write_text("# Prefs\n\n## Tone\n\nWarm, concise.\nNo emoji.\n\n## Other\n\nx\n")
    code, out, _ = run("extract", "--text=hi", root=vault)
    assert code == 0 and out["tone"] == "Warm, concise.\nNo emoji." and out["tone_source"] == "preferences"


def test_tone_empty_section_is_default(run, vault):
    (vault / "anatomy" / "preferences.md").write_text("## Tone\n\n## Other\nx\n")
    code, out, _ = run("extract", "--text=hi", root=vault)
    assert out["tone_source"] == "default"


def test_tone_bad_utf8_is_default(run, vault):
    (vault / "anatomy" / "preferences.md").write_bytes(b"## Tone\n\n\xff\xfe\n")
    code, out, _ = run("extract", "--text=hi", root=vault)
    assert code == 0 and out["tone_source"] == "default"


def test_read_only(run, vault, tree=None):
    (vault / "anatomy" / "preferences.md").write_text("## Tone\n\nwarm\n")
    before = sorted(p.name for p in vault.rglob("*"))
    run("extract", f"--text={SAMPLE}", root=vault)
    assert sorted(p.name for p in vault.rglob("*")) == before


def test_verify_ok(run):
    polished = "Done! Check https://example.com/a?b=1, @gianluca — see [[projects/x|X]]; I ran `make test` on 2026-12-03 for 42.5 items."
    code, out, _ = run("verify", f"--text={SAMPLE}", f"--polished={polished}")
    assert code == 0 and out["status"] == "ok" and out["text"] == polished
    assert len(out["protected"]) == 6


def test_verify_unchanged_natural(run):
    code, out, _ = run("verify", "--text=Hello there.", "--polished=Hello there.")
    assert code == 0 and out["text"] == "Hello there." and out["protected"] == []


def test_verify_reordered_ok(run):
    code, out, _ = run("verify", "--text=a @x then 5", "--polished=5 comes after @x, a")
    assert code == 0


def test_verify_lost_span(run):
    code, out, _ = run("verify", f"--text={SAMPLE}", "--polished=Done, see the link, ping @gianluca, [[projects/x|X]], `make test`, 2026-12-03, 42.5.")
    err = out["errors"][0]
    assert code == 1 and err["code"] == "PROTECTED_SPAN_LOST"
    assert err["missing"] == ["https://example.com/a?b=1"]


def test_verify_altered_span(run):
    code, out, _ = run("verify", "--text=see [[a b]] and 12", "--polished=see [[a-b]] and 12")
    assert out["errors"][0]["missing"] == ["[[a b]]"]


def test_verify_duplicate_span_count(run):
    code, out, _ = run("verify", "--text=@x and @x", "--polished=@x only")
    assert code == 1 and out["errors"][0]["missing"] == ["@x"]


def test_verify_requires_polished(run):
    code, out, _ = run("verify", "--text=hi")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_verify_empty_polished(run):
    code, out, _ = run("verify", "--text=hi", "--polished= ")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_verify_original_stdin(run):
    code, out, _ = run("verify", "--polished=hi @bob", stdin="yo @bob")
    assert code == 0
