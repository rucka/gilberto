import pytest

SAMPLE = "Task done: see https://example.com/a?b=1, ping @gianluca, mail ann@x.io, note [[projects/x|X]], run `make test` for 42.5 items."
IT = "Fatto: vedi https://example.com/a?b=1, avvisa @gianluca, scrivi a ann@x.io, nota [[projects/x|X]], esegui `make test` per 42,5 elementi."


def spans(run, text):
    code, out, _ = run("extract", "--to=it", f"--text={text}")
    assert code == 0
    return [p["text"] for p in out["protected"]]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("see https://example.com/a?b=1, ok", ["https://example.com/a?b=1"]),
        ("see (https://example.com/x) ok.", ["https://example.com/x"]),
        ("link [[projects/x|X]] here", ["[[projects/x|X]]"]),
        ("ping @gianluca now", ["@gianluca"]),
        ("mail a@b.com now", ["a@b.com"]),
        ("run `make test` now", ["`make test`"]),
        ("```py\nx = 1\n```", ["```py\nx = 1\n```"]),
        ("on 2026-12-03 for 42.5", []),
        ("plain words only", []),
        ("`a @b [[c]] http://x.io` after", ["`a @b [[c]] http://x.io`"]),
    ],
)
def test_extract_spans(run, text, expected):
    assert spans(run, text) == expected


def test_extract_shape(run):
    code, out, _ = run("extract", "--to=IT", "--from=en", f"--text={SAMPLE}")
    assert code == 0 and out["status"] == "ok" and out["text"] == SAMPLE
    assert out["to"] == "it" and out["from"] == "en"
    assert all(SAMPLE[p["start"] : p["end"]] == p["text"] for p in out["protected"])
    assert [p["kind"] for p in out["protected"]] == ["url", "mention", "email", "wikilink", "code"]


def test_extract_from_default_auto(run):
    _, out, _ = run("extract", "--to=it", "--text=hi")
    assert out["from"] == "auto"


def test_extract_stdin(run):
    code, out, _ = run("extract", "--to=it", stdin="hi @bob")
    assert code == 0 and out["text"] == "hi @bob"


@pytest.mark.parametrize("to", ["it", "en", "pt-BR", "zh-Hant", "fil"])
def test_valid_langs(run, to):
    code, out, _ = run("extract", f"--to={to}", "--text=x")
    assert code == 0 and out["to"] == to.lower()


@pytest.mark.parametrize("lang", ["", "i", "italian language", "it_IT", "1t", "it-", "x" * 20])
def test_invalid_lang(run, lang):
    code, out, _ = run("extract", f"--to={lang}", "--text=x")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_LANG"
    code, out, _ = run("extract", "--to=it", f"--from={lang}", "--text=x")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_LANG"


def test_missing_to(run):
    code, out, _ = run("extract", "--text=x")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


@pytest.mark.parametrize("text", ["", "   \n\t"])
def test_empty_invalid_args(run, text):
    code, out, _ = run("extract", "--to=it", f"--text={text}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_oversize(run, mod):
    code, out, _ = run("extract", "--to=it", "--text=" + "a" * (mod.MAX_BYTES + 1))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"
    code, _, _ = run("extract", "--to=it", "--text=" + "a" * mod.MAX_BYTES)
    assert code == 0


def test_non_utf8_stdin(run):
    code, out, _ = run("extract", "--to=it", stdin=b"\xff\xfe")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ENCODING"


def test_unknown_command_and_flag(run):
    assert run("nope", "--to=it")[0] == 1
    code, out, _ = run("extract", "--to=it", "--bogus=1", "--text=x")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_verify_ok(run):
    code, out, _ = run("verify", "--to=it", f"--text={SAMPLE}", f"--translated={IT}")
    assert code == 0 and out["status"] == "ok" and out["text"] == IT and out["to"] == "it"
    assert [p["text"] for p in out["protected"]][0] == "https://example.com/a?b=1"


def test_verify_any_order(run):
    code, _, _ = run("verify", "--to=it", "--text=@a and @b", "--translated=@b e @a")
    assert code == 0


def test_verify_lost_span(run):
    code, out, _ = run("verify", "--to=it", f"--text={SAMPLE}", "--translated=Fatto: avvisa @gianluca")
    assert code == 1 and out["status"] == "error"
    e = out["errors"][0]
    assert e["code"] == "PROTECTED_SPAN_LOST"
    assert e["missing"] == ["https://example.com/a?b=1", "ann@x.io", "[[projects/x|X]]", "`make test`"]


def test_verify_duplicate_count(run):
    code, out, _ = run("verify", "--to=it", "--text=@a and @a", "--translated=@a")
    assert code == 1 and out["errors"][0]["missing"] == ["@a"]


def test_verify_translated_required(run):
    code, out, _ = run("verify", "--to=it", "--text=x")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_verify_empty_translated(run):
    code, out, _ = run("verify", "--to=it", "--text=x", "--translated= ")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_verify_stdin_original(run):
    code, _, _ = run("verify", "--to=it", "--translated=ciao @bob", stdin="hi @bob")
    assert code == 0


def test_read_only_stdlib(mod):
    import ast

    names = {n.names[0].name.split(".")[0] for n in ast.walk(ast.parse(open(mod.__file__).read())) if isinstance(n, ast.Import)}
    assert not names & {"urllib", "socket", "http", "requests", "subprocess"}
