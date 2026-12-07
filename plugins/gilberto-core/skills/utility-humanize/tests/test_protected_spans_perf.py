import time

import pytest

N = 30_000
LIMIT = 1.0


@pytest.mark.parametrize("text", ["a" * N, "é" * N], ids=["ascii-run", "unicode-run"])
def test_extract_linear_on_long_run(mod, text):
    start = time.perf_counter()
    mod.extract(text)
    assert time.perf_counter() - start < LIMIT


SYMBOL_RUNS = [("-" * 40_000, "hyphen-run"), ("a." * 20_000, "dot-run"), ("a+" * 20_000, "plus-run")]
WORD_RUNS = [("a1" * 20_000, "alnum-run"), ("a_" * 20_000, "underscore-run")]
AT_RUNS = [
    ("a" * 10_000 + "@" + "a" * 10_000, "letters-at-nodomain"),
    ("a1" * 5_000 + "@" + "b" * 10_000, "alnum-at-nodomain"),
]


def _assert_fast(mod, text):
    start = time.perf_counter()
    mod.extract(text)
    assert time.perf_counter() - start < LIMIT


@pytest.mark.parametrize("text", [t for t, _ in SYMBOL_RUNS], ids=[i for _, i in SYMBOL_RUNS])
def test_extract_symbol_run_fast(mod, text):
    _assert_fast(mod, text)


@pytest.mark.parametrize("text", [t for t, _ in WORD_RUNS], ids=[i for _, i in WORD_RUNS])
def test_extract_mixed_word_run_fast(mod, text):
    _assert_fast(mod, text)


@pytest.mark.parametrize("text", [t for t, _ in AT_RUNS], ids=[i for _, i in AT_RUNS])
def test_extract_word_run_with_at_fast(mod, text):
    _assert_fast(mod, text)


def test_verify_linear_on_long_word_run(run):
    text = "a" * N
    start = time.perf_counter()
    code, _, _ = run("verify", f"--text={text}", f"--polished={text}")
    assert time.perf_counter() - start < LIMIT
    assert code == 0
