import os

from bw_helpers import URL

from _lib import frontmatter
from _lib.connector import ConnectorError
from _lib.result import MechanicError

BODY = "members only\n"
UNAVAILABLE = ConnectorError("provider", reason="browseros-unavailable", detail="refused")


def files(root):
    return sorted(f for f in os.listdir(root / "_ingest") if f.endswith(".md"))


def test_ac4_needs_login_runs_browseros_only(run, root, backends):
    calls = backends(download_html=("x", "x"), agent_browser=("x", "x"), browseros=("Members", BODY))
    code, out, _ = run(f"--url={URL}", "--needs-login")
    assert code == 0 and calls == ["browseros"]
    assert frontmatter.parse((root / out["written"][0]).read_text())[0]["fetched-by"] == "browseros"


def test_ac4_auth_required_from_download_html_escalates_to_browseros(run, backends):
    calls = backends(download_html=ConnectorError("auth", status=403), agent_browser=("x", "x"), browseros=("Members", BODY))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and calls == ["download-html", "browseros"]


def test_auth_required_from_agent_browser_escalates_to_browseros(run, backends):
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=ConnectorError("auth", status=401), browseros=("M", BODY))
    code, _, _ = run(f"--url={URL}")
    assert code == 0 and calls == ["download-html", "agent-browser", "browseros"]


def test_ac4_browseros_unreachable_no_silent_downgrade(run, root, backends):
    calls = backends(download_html=("static", BODY), agent_browser=("spa", BODY), browseros=UNAVAILABLE)
    code, out, _ = run(f"--url={URL}", "--needs-login")
    assert code == 1 and out["errors"][0]["code"] == "provider" and out["errors"][0]["reason"] == "browseros-unavailable"
    assert calls == ["browseros"] and files(root) == []


def test_auth_escalation_then_unreachable_is_not_downgraded(run, root, backends):
    calls = backends(download_html=ConnectorError("auth", status=403), agent_browser=("spa", BODY), browseros=UNAVAILABLE)
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and out["errors"][0]["reason"] == "browseros-unavailable"
    assert calls == ["download-html", "browseros"] and files(root) == []


def test_explicit_browseros(run, backends):
    calls = backends(browseros=("M", BODY), download_html=("x", "x"))
    run(f"--url={URL}", "--backend=browseros")
    assert calls == ["browseros"]
