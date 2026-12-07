import pytest

URL = "https://x.io/a"


def verify(run, text, translated, to="zh"):
    return run("verify", f"--to={to}", f"--text={text}", f"--translated={translated}")


def url_spans(run, text):
    code, out, _ = run("extract", "--to=zh", f"--text={text}")
    assert code == 0
    return [p["text"] for p in out["protected"] if p["kind"] == "url"]


# r0-1 row W1 - zh translation with CJK glued before and after the URL verifies ok
def test_verify_zh_cjk_glued_both_sides(run):
    code, out, _ = verify(run, f"see {URL} now", f"\u8be6\u89c1{URL}\u4e86\u89e3")
    assert code == 0 and out["status"] == "ok", (code, out)


# r0-1 row W2 - fullwidth full stop right after the URL is not part of it
def test_verify_zh_fullwidth_period_after_url(run):
    code, out, _ = verify(run, f"see {URL} now", f"\u8be6\u89c1 {URL}\u3002")
    assert code == 0 and out["status"] == "ok", (code, out)


# r0-1 row W3 - ja: hiragana/katakana/kanji adjacent to the URL
@pytest.mark.parametrize("translated", [f"{URL}\u3092\u898b\u3066", f"\u8a73\u7d30\u306f{URL}\u3067\u3059", f"\u30ea\u30f3\u30af{URL}\u30ea\u30f3\u30af"])
def test_verify_ja_kana_kanji_adjacent(run, translated):
    code, out, _ = verify(run, f"see {URL} now", translated, to="ja")
    assert code == 0 and out["status"] == "ok", (code, out)


# r0-1 row W4 - extract stops the URL at each fullwidth punctuation / CJK / hangul boundary
@pytest.mark.parametrize(
    "tail",
    ["\u3002", "\uff0c", "\u3001", "\uff01", "\uff1f", "\uff1a", "\uff1b", "\uff09", "\u300d", "\u3011", "\u300a", "\u300b", "\u3008", "\u3009", "\u300e", "\u300f", "\u3010", "\uff08", "\uff5e", "\u4e86\u89e3", "\u3067\u3059", "\u30c6\u30b9\u30c8", "\ud55c\uad6d"],
)
def test_extract_url_stops_at_non_ascii_boundary(run, tail):
    assert url_spans(run, f"\u8be6\u89c1{URL}{tail}") == [URL]


# r0-1 row W5 - two URLs separated only by a CJK char are two spans
def test_extract_two_urls_cjk_separated(run):
    assert url_spans(run, f"{URL}\u548c{URL}b") == [URL, f"{URL}b"]


# r0-1 row C1 - ASCII-space-delimited zh translation still verifies
def test_verify_zh_space_delimited_control(run):
    code, out, _ = verify(run, f"see {URL} now", f"\u8be6\u89c1 {URL} \u4e86\u89e3")
    assert code == 0 and out["status"] == "ok"


# r0-1 row C2 - translation that really drops the URL still fails PROTECTED_SPAN_LOST
def test_verify_zh_dropped_url_still_fails_control(run):
    code, out, _ = verify(run, f"see {URL} now", "\u8be6\u89c1\u4e86\u89e3")
    assert code == 1 and out["errors"][0]["code"] == "PROTECTED_SPAN_LOST"
    assert out["errors"][0]["missing"] == [URL]


# r0-1 row C3 - ASCII trailing punctuation and query/percent-encoding behavior unchanged
@pytest.mark.parametrize(
    "text,expected",
    [
        ("see https://example.com/a?b=1, ok", ["https://example.com/a?b=1"]),
        ("see https://example.com/p%E4%B8%AD/x. ok", ["https://example.com/p%E4%B8%AD/x"]),
        ("see (https://example.com/x) ok.", ["https://example.com/x"]),
    ],
)
def test_extract_ascii_url_unchanged_control(run, text, expected):
    assert url_spans(run, text) == expected


# r0-1 row I1 - URL swallowing must not hide the mention that follows a fullwidth stop
def test_extract_url_then_mention_after_cjk_punct(run):
    code, out, _ = run("extract", "--to=zh", f"--text={URL}\u3002 @bob")
    assert code == 0
    assert [(p["kind"], p["text"]) for p in out["protected"]] == [("url", URL), ("mention", "@bob")]


# r0-1 row C4 - literal non-ASCII non-CJK chars (accented Latin, Cyrillic, IRI path) stay inside the url span
NON_ASCII_URLS = ["https://x.io/caf\u00e9/\u0434\u0430", "https://x.io/caf\u00e9", "https://x.io/\u0434\u0430/\u043d\u0435\u0442", "https://m\u00fcnchen.de/stra\u00dfe"]


@pytest.mark.parametrize("url", NON_ASCII_URLS)
def test_extract_non_ascii_non_cjk_url_kept_whole_control(run, url):
    code, out, _ = run("extract", "--to=fr", f"--text=voir {url} ok")
    assert code == 0
    assert [p["text"] for p in out["protected"] if p["kind"] == "url"] == [url]


@pytest.mark.parametrize("url,to", [(NON_ASCII_URLS[0], "fr"), (NON_ASCII_URLS[2], "ru"), (NON_ASCII_URLS[3], "de")])
def test_verify_non_ascii_non_cjk_url_kept_verbatim_control(run, url, to):
    code, out, _ = verify(run, f"see {url} now", f"voir {url} ok", to=to)
    assert code == 0 and out["status"] == "ok", (code, out)


def test_verify_zh_fullwidth_brackets_around_url(run):
    code, out, _ = verify(run, f"see {URL} now", f"\u3010{URL}\u3011")
    assert code == 0 and out["status"] == "ok", (code, out)
