import json
import re
from pathlib import Path

import pytest
from _browser import agent_browser, net, proc
from _lib.connector import ConnectorError
from _lib.result import MechanicError

URL = "https://spa.example.com/app"
PAGE = "# Hello\n\nRendered by JavaScript.\n" + "More text. " * 20


class Cli:
    """Stub agent-browser: records every argv; `open`/`read` answers are JSON envelopes like the real CLI."""

    def __init__(self, open_=None, read=None, fail=None, close_fail=False):
        self.open = open_ or {"success": True, "data": {"title": "Page Title", "url": URL}, "error": None}
        self.read = read or {"success": True, "data": {"content": PAGE, "finalUrl": URL, "source": "active-tab-html", "truncated": False}, "error": None}
        self.fail, self.close_fail, self.calls = fail or {}, close_fail, []

    def __call__(self, argv, timeout, env=None):
        self.calls.append((argv, timeout))
        cmd = argv[argv.index("--json") + 1] if "--json" in argv else argv[3]
        if cmd in self.fail and isinstance(self.fail[cmd], Exception):
            raise self.fail[cmd]
        if cmd == "close":
            if self.close_fail:
                raise ConnectorError("provider", reason="timeout")
            return 0, "✓ Browser closed", ""
        res = {"open": self.open, "read": self.read}[cmd]
        return (0 if res["success"] else 1), json.dumps(res), ""

    @property
    def cmds(self):
        return [a[a.index("--json") + 1] if "--json" in a else a[3] for a, _ in self.calls]


@pytest.fixture(autouse=True)
def public(monkeypatch):
    monkeypatch.setattr(net, "_resolve", lambda host: ["93.184.216.34"])


@pytest.fixture
def cli(monkeypatch):
    def set_(**kw):
        c = Cli(**kw)
        monkeypatch.setattr(proc, "run", c)
        return c

    return set_


def test_pin_is_exact_and_mirrors_requirements_file():
    assert re.fullmatch(r"\d+\.\d+\.\d+", agent_browser.PIN)
    req = (Path(agent_browser.__file__).resolve().parents[2] / "npm-requirements.txt").read_text().split()
    assert req == [f"agent-browser@{agent_browser.PIN}"]


def test_success_returns_title_and_markdown(cli):
    c = cli()
    title, body = agent_browser.fetch(URL, {})
    assert title == "Page Title" and body == PAGE.strip() + "\n"
    assert c.cmds == ["open", "read", "close"]


def test_every_call_uses_one_isolated_session_and_json(cli):
    c = cli()
    agent_browser.fetch(URL, {})
    sessions = {a[a.index("--session") + 1] for a, _ in c.calls}
    assert len(sessions) == 1 and re.fullmatch(r"gilberto-browse-[0-9a-f]{12}", sessions.pop())
    assert all(a[0] == "agent-browser" for a, _ in c.calls)
    assert c.calls[0][0][-2:] == ["open", URL]


def test_two_fetches_use_different_sessions(cli):
    c = cli()
    agent_browser.fetch(URL, {})
    agent_browser.fetch(URL, {})
    assert len({a[a.index("--session") + 1] for a, _ in c.calls}) == 2


def test_timeouts_bounded_under_120_total(cli):
    c = cli()
    agent_browser.fetch(URL, {})
    assert sum(t for _, t in c.calls) < 120


def test_empty_page_is_no_content_and_session_closed(cli):
    c = cli(read={"success": True, "data": {"content": "  \n", "finalUrl": URL}, "error": None})
    with pytest.raises(MechanicError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == "NO_CONTENT" and c.cmds[-1] == "close"


@pytest.mark.parametrize("title,content", [
    ("Just a moment...", "Checking your browser before accessing the site."),
    ("Attention Required! | Cloudflare", "Please enable cookies."),
    ("Example", "Please verify you are human to continue"),
    ("Access Denied", "x"),
])
def test_bot_wall_is_provider_blocked_not_content(cli, title, content):
    c = cli(open_={"success": True, "data": {"title": title, "url": URL}, "error": None}, read={"success": True, "data": {"content": content, "finalUrl": URL}, "error": None})
    with pytest.raises(ConnectorError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == "provider" and e.value.extra["reason"] == "blocked" and c.cmds[-1] == "close"


def test_long_article_mentioning_captcha_is_content(cli):
    text = "How captcha systems work. " + "word " * 600
    cli(read={"success": True, "data": {"content": text, "finalUrl": URL}, "error": None})
    assert agent_browser.fetch(URL, {})[1].startswith("How captcha")


def test_timeout_is_provider_and_session_closed(cli):
    c = cli(fail={"read": ConnectorError("provider", reason="timeout", command="agent-browser")})
    with pytest.raises(ConnectorError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == "provider" and e.value.extra["reason"] == "timeout" and c.cmds[-1] == "close"


def test_open_timeout_still_closes(cli):
    c = cli(fail={"open": ConnectorError("provider", reason="timeout", command="agent-browser")})
    with pytest.raises(ConnectorError):
        agent_browser.fetch(URL, {})
    assert c.cmds == ["open", "close"]


def test_close_failure_never_masks_the_result(cli):
    cli(close_fail=True)
    assert agent_browser.fetch(URL, {})[0] == "Page Title"


@pytest.mark.parametrize("error,code", [
    ("net::ERR_HTTP_RESPONSE_CODE_FAILURE 403 Forbidden", "auth"),
    ("HTTP 401 Unauthorized", "auth"),
    ("Navigation failed: 404", "not-found"),
    ("net::ERR_NAME_NOT_RESOLVED", "not-found"),
    ("HTTP 429 Too Many Requests", "rate-limit"),
    ("browser crashed", "provider"),
])
def test_cli_errors_map_to_connector_codes(cli, error, code):
    c = cli(open_={"success": False, "data": None, "error": error})
    with pytest.raises(ConnectorError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == code and c.cmds == ["open", "close"]


def test_unreadable_cli_output_is_provider(monkeypatch):
    monkeypatch.setattr(proc, "run", lambda argv, timeout, env=None: (0, "not json", ""))
    with pytest.raises(ConnectorError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == "provider"


def test_cli_missing_is_provider_not_installed(monkeypatch):
    import subprocess

    def boom(*a, **k):
        raise FileNotFoundError()

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(ConnectorError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == "provider" and "not installed" in e.value.extra["reason"]


def test_non_public_start_url_never_launches_a_browser(cli, monkeypatch):
    c = cli()
    monkeypatch.setattr(net, "_resolve", lambda host: ["10.0.0.5"])
    with pytest.raises(MechanicError) as e:
        agent_browser.fetch("https://intranet.example.com/", {})
    assert e.value.code == "INVALID_URL" and c.calls == []


def test_redirect_to_non_public_host_is_rejected_after_close(cli, monkeypatch):
    c = cli(read={"success": True, "data": {"content": PAGE, "finalUrl": "http://169.254.169.254/latest"}, "error": None})
    monkeypatch.setattr(net, "_resolve", lambda host: [host] if host[0].isdigit() else ["93.184.216.34"])
    with pytest.raises(MechanicError) as e:
        agent_browser.fetch(URL, {})
    assert e.value.code == "INVALID_URL" and c.cmds[-1] == "close"
