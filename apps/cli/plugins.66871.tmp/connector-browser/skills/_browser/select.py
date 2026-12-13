"""Pure backend selection: no network, no clock, no I/O."""

BACKENDS = ("download-html", "agent-browser", "browseros")
CHOICES = ("auto", *BACKENDS)


def select_backend(url, flags, prior_result=None):
    """-> next backend to try, or None when the chain is exhausted.

    flags: `backend` (auto|<backend>, default auto), `needs_login` (bool).
    prior_result: None before the first attempt, else `{"backend", "code"}` of the attempt that just failed
    (code `NO_CONTENT` | `auth-required` | anything else = terminal).
    An explicit backend never falls back; `needs_login` goes straight to browseros (no downgrade, no second try).
    `url` is part of the contract for host rules; none exist yet.
    """
    backend = flags.get("backend", "auto")
    if backend not in CHOICES:
        raise ValueError(f"unknown backend: {backend}")
    if backend != "auto":
        return backend if prior_result is None else None
    if flags.get("needs_login"):
        return "browseros" if prior_result is None else None
    if prior_result is None:
        return "download-html"
    prev, code = prior_result["backend"], prior_result["code"]
    if prev not in BACKENDS:
        raise ValueError(f"unknown backend: {prev}")
    if prev == "browseros":
        return None
    if code == "auth-required":
        return "browseros"
    if prev == "download-html" and code == "NO_CONTENT":
        return "agent-browser"
    return None
