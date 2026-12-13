import copy
import itertools

import pytest
from _browser.select import BACKENDS, select_backend

URL = "https://example.com/a"
CODES = ("NO_CONTENT", "auth-required", "blocked", "not-found", "rate-limit", "provider", "whatever")


def chain(flags, fail):
    """Walk the selector; `fail(backend)` -> code of that attempt. -> backends tried in order."""
    tried, prior = [], None
    while (b := select_backend(URL, flags, prior)) is not None:
        tried.append(b)
        assert len(tried) <= len(BACKENDS), "selector loops"
        prior = {"backend": b, "code": fail(b)}
    return tried


def test_auto_first_is_download_html():
    assert select_backend(URL, {}) == "download-html"
    assert select_backend(URL, {"backend": "auto"}) == "download-html"


def test_auto_no_content_escalates_to_agent_browser():
    assert select_backend(URL, {}, {"backend": "download-html", "code": "NO_CONTENT"}) == "agent-browser"


@pytest.mark.parametrize("prev", ("download-html", "agent-browser"))
def test_auto_auth_required_escalates_to_browseros(prev):
    assert select_backend(URL, {}, {"backend": prev, "code": "auth-required"}) == "browseros"


@pytest.mark.parametrize("prev,code", [(p, c) for p in BACKENDS for c in CODES if (p, c) not in {("download-html", "NO_CONTENT"), ("download-html", "auth-required"), ("agent-browser", "auth-required")}])
def test_every_other_prior_is_terminal(prev, code):
    assert select_backend(URL, {}, {"backend": prev, "code": code}) is None


@pytest.mark.parametrize("code", CODES)
def test_browseros_failure_never_downgrades(code):
    assert select_backend(URL, {}, {"backend": "browseros", "code": code}) is None


def test_needs_login_goes_straight_to_browseros():
    assert select_backend(URL, {"needs_login": True}) == "browseros"
    assert chain({"needs_login": True}, lambda b: "NO_CONTENT") == ["browseros"]


@pytest.mark.parametrize("b", BACKENDS)
@pytest.mark.parametrize("code", CODES)
def test_explicit_backend_runs_once_no_fallback(b, code):
    assert chain({"backend": b}, lambda _: code) == [b]


def test_explicit_backend_wins_over_needs_login():
    assert select_backend(URL, {"backend": "agent-browser", "needs_login": True}) == "agent-browser"


def test_auto_full_escalation_paths():
    assert chain({}, lambda b: "NO_CONTENT") == ["download-html", "agent-browser"]
    assert chain({}, lambda b: "auth-required") == ["download-html", "browseros"]
    assert chain({}, lambda b: {"download-html": "NO_CONTENT"}.get(b, "auth-required")) == ["download-html", "agent-browser", "browseros"]


def test_unknown_backend_flag_or_prior_rejected():
    with pytest.raises(ValueError):
        select_backend(URL, {"backend": "firefox"})
    with pytest.raises(ValueError):
        select_backend(URL, {}, {"backend": "firefox", "code": "NO_CONTENT"})


def test_exhaustive_chains_terminate_without_repeats_and_never_skip_login_rule():
    for needs_login, backend, codes in itertools.product((False, True), ("auto", *BACKENDS), itertools.product(CODES, repeat=3)):
        script = dict(zip(BACKENDS, codes))
        tried = chain({"backend": backend, "needs_login": needs_login}, lambda b: script[b])
        assert len(tried) == len(set(tried))
        if backend == "auto" and needs_login:
            assert tried == ["browseros"]
        if backend == "auto" and not needs_login:
            assert tried[0] == "download-html"
            assert "browseros" not in tried[:-1]


def test_pure_inputs_not_mutated():
    flags, prior = {"backend": "auto", "needs_login": False}, {"backend": "download-html", "code": "NO_CONTENT"}
    before = copy.deepcopy((flags, prior))
    select_backend(URL, flags, prior)
    assert (flags, prior) == before
