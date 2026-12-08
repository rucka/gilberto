import os

import pytest
from bw_helpers import URL

from _lib.connector import ConnectorError
from _lib.result import MechanicError

BODY = "rendered body\n"


def files(root):
    return sorted(f for f in os.listdir(root / "_ingest") if f.endswith(".md"))


def test_ac3_no_content_escalates_to_agent_browser(run, root, backends, mod):
    from _lib import frontmatter

    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=("SPA Page", BODY), browseros=("x", "x"))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and calls == ["download-html", "agent-browser"]
    assert frontmatter.parse((root / out["written"][0]).read_text())[0]["fetched-by"] == "agent-browser"


def test_explicit_agent_browser_skips_download_html(run, backends):
    calls = backends(download_html=("x", "x"), agent_browser=("T", BODY))
    run(f"--url={URL}", "--backend=agent-browser")
    assert calls == ["agent-browser"]


def test_explicit_backend_does_not_fall_back(run, root, backends):
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=("x", "x"))
    code, out, _ = run(f"--url={URL}", "--backend=download-html")
    assert code == 1 and out["errors"][0]["code"] == "NO_CONTENT" and calls == ["download-html"] and files(root) == []


def test_bot_wall_is_provider_blocked_no_escalation_nothing_written(run, root, backends):
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=ConnectorError("provider", reason="blocked"), browseros=("x", "x"))
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and out["errors"][0] == {"code": "provider", "reason": "blocked"}
    assert calls == ["download-html", "agent-browser"] and files(root) == []


def test_empty_after_agent_browser_is_no_content(run, backends):
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=MechanicError("NO_CONTENT", url=URL), browseros=("x", "x"))
    code, out, _ = run(f"--url={URL}")
    assert out["errors"][0]["code"] == "NO_CONTENT" and calls == ["download-html", "agent-browser"]


def test_stray_oserror_in_an_adapter_is_a_provider_error(run, root, backends):
    backends(download_html=OSError("connection reset"))
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and out["errors"][0] == {"code": "provider", "reason": "connection reset"} and files(root) == []


def test_failing_download_html_with_other_error_does_not_escalate(run, backends):
    calls = backends(download_html=ConnectorError("rate-limit", status=429), agent_browser=("x", "x"))
    code, out, _ = run(f"--url={URL}")
    assert out["errors"][0]["code"] == "rate-limit" and calls == ["download-html"]
