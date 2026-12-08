import json
import os

import pytest
from bw_helpers import URL
from mcp_stub import Stub

from _browser import agent_browser, net, proc, setup
from _lib import frontmatter
from _lib.connector import ConnectorError
from _lib.result import MechanicError

PIN = agent_browser.PIN
PREFS = "anatomy/preferences.md"


class System:
    """Stub machine: `version` = installed agent-browser (None = absent); every spawned argv recorded."""

    def __init__(self, version=None, install_fail=False, smoke_ok=True):
        self.version, self.install_fail, self.smoke_ok, self.calls = version, install_fail, smoke_ok, []

    def __call__(self, argv, timeout, env=None):
        self.calls.append(list(argv))
        if argv[0] == "npm":
            if self.install_fail:
                return 1, "", "EACCES permission denied"
            self.version = PIN
            return 0, "", ""
        if argv[0] != "agent-browser":
            raise AssertionError(argv)
        if self.version is None:
            raise ConnectorError("provider", reason="agent-browser not installed")
        if argv[1:] == ["--version"]:
            return 0, f"agent-browser {self.version}\n", ""
        if argv[1:] == ["install"]:
            return 0, "", ""
        cmd = argv[argv.index("--json") + 1] if "--json" in argv else argv[3]
        if cmd == "open":
            return 0, json.dumps({"success": True, "data": {"title": "ok"}, "error": None}), ""
        if cmd == "read":
            return 0, json.dumps({"success": True, "data": {"content": "# gilberto-smoke" if self.smoke_ok else "", "finalUrl": "x"}, "error": None}), ""
        return 0, "closed", ""

    @property
    def installs(self):
        return [c for c in self.calls if c[0] == "npm" or c[:2] == ["agent-browser", "install"]]

    @property
    def browsers(self):
        return [c for c in self.calls if "open" in c]


class Prompts:
    def __init__(self, *answers, default=True):
        self.answers, self.default, self.asked = list(answers), default, []

    def __call__(self, prompt):
        self.asked.append(prompt)
        return self.answers.pop(0) if self.answers else self.default


@pytest.fixture
def sysm(monkeypatch):
    def set_(**kw):
        s = System(**kw)
        monkeypatch.setattr(proc, "run", s)
        return s

    return set_


@pytest.fixture
def ask(monkeypatch):
    def set_(*answers, interactive=True, default=True):
        p = Prompts(*answers, default=default)
        monkeypatch.setattr(setup, "confirm", p)
        monkeypatch.setattr(setup, "interactive", lambda env: interactive)
        return p

    return set_


@pytest.fixture(autouse=True)
def public(monkeypatch):
    monkeypatch.setattr(net, "_resolve", lambda host: ["93.184.216.34"])


def prefs(root):
    p = root / PREFS
    return p.read_text() if p.exists() else None


def record(root, text):
    (root / "anatomy").mkdir(exist_ok=True)
    (root / PREFS).write_text(text)


def bk(out, name):
    return out["backends"][name]


# -- --check --


def test_check_reports_every_backend_with_the_contract_shape(run, sysm):
    sysm(version=None)
    code, out, _ = run("--check", env={"BROWSEROS_MCP_URL": "http://127.0.0.1:9/mcp"})
    assert code == 0 and out["status"] == "ok" and out["written"] == [] and out["errors"] == []
    assert set(out["backends"]) == {"download-html", "agent-browser", "browseros"}
    assert all(set(v) == {"configured", "version", "missing"} for v in out["backends"].values())
    assert bk(out, "download-html") == {"configured": True, "version": None, "missing": []}


def test_check_missing_agent_browser(run, sysm):
    sysm(version=None)
    _, out, _ = run("--check", "--backend=agent-browser")
    assert out["backends"] == {"agent-browser": {"configured": False, "version": None, "missing": ["binary", "preference"]}}


def test_check_partial_binary_installed_not_recorded(run, sysm):
    sysm(version=PIN)
    assert bk(run("--check", "--backend=agent-browser")[1], "agent-browser") == {"configured": False, "version": PIN, "missing": ["preference"]}


def test_check_partial_wrong_version(run, sysm, root):
    sysm(version="0.44.0")
    record(root, f"## Integrations\n- agent-browser: {PIN}\n")
    assert bk(run("--check", "--backend=agent-browser")[1], "agent-browser") == {"configured": False, "version": "0.44.0", "missing": [f"version:{PIN}"]}


def test_check_recorded_but_binary_gone_is_partial(run, sysm, root):
    sysm(version=None)
    record(root, f"## Integrations\n- agent-browser: {PIN}\n")
    assert bk(run("--check", "--backend=agent-browser")[1], "agent-browser")["missing"] == ["binary"]


def test_check_configured(run, sysm, root):
    sysm(version=PIN)
    record(root, f"# Prefs\n\n## Integrations\n- youtube: default\n- agent-browser: {PIN}\n")
    assert bk(run("--check", "--backend=agent-browser")[1], "agent-browser") == {"configured": True, "version": PIN, "missing": []}


def test_check_browseros_probes_the_mcp_and_reports_server_version(run, root):
    with Stub() as s:
        _, out, _ = run("--check", "--backend=browseros", env={"BROWSEROS_MCP_URL": s.url})
        assert bk(out, "browseros") == {"configured": False, "version": None, "missing": ["preference"]}
        record(root, f"## Integrations\n- browseros: {s.url}\n")
        assert bk(run("--check", "--backend=browseros", env={"BROWSEROS_MCP_URL": s.url})[1], "browseros")["configured"] is True


def test_check_browseros_unreachable_and_missing_tools(run):
    _, out, _ = run("--check", "--backend=browseros", env={"BROWSEROS_MCP_URL": "http://127.0.0.1:9/mcp"})
    assert bk(out, "browseros")["missing"] == ["browseros-unavailable", "preference"]
    with Stub(tools=()) as s:
        _, out, _ = run("--check", "--backend=browseros", env={"BROWSEROS_MCP_URL": s.url})
    assert bk(out, "browseros")["missing"] == ["browseros-tool-missing", "tool:navigate", "tool:content", "preference"]


# -- --setup, interactive --


def test_setup_from_nothing_confirms_installs_smokes_and_persists(run, sysm, ask, root):
    s = sysm(version=None)
    p = ask()
    code, out, _ = run("--setup=agent-browser")
    assert code == 0 and out["written"] == [PREFS]
    assert s.installs[0] == ["npm", "install", "-g", f"agent-browser@{PIN}"] and s.installs[1] == ["agent-browser", "install"]
    assert len(s.browsers) >= 1 and any("close" in c for c in s.calls)  # smoke ran and closed its session
    assert len(p.asked) == 2 and "npm install -g" in p.asked[0] and "preferences.md" in p.asked[1]
    assert prefs(root) == f"## Integrations\n- agent-browser: {PIN}\n"
    assert bk(out, "agent-browser") == {"configured": True, "version": PIN, "missing": []}


def test_setup_bare_defaults_to_agent_browser(run, sysm, ask, root):
    sysm(version=None)
    ask()
    run("--setup")
    assert "agent-browser" in prefs(root)


def test_setup_backend_flag_selects_target(run, sysm, ask, root):
    sysm(version=PIN)
    ask()
    run("--setup", "--backend=agent-browser")
    assert prefs(root) == f"## Integrations\n- agent-browser: {PIN}\n"


def test_ac9_rerun_after_setup_is_idempotent_no_reinstall_no_write(run, sysm, ask, root):
    s = sysm(version=None)
    p = ask()
    run("--setup=agent-browser")
    before, installs, asked = prefs(root), len(s.installs), len(p.asked)
    s.calls.clear()
    code, out, _ = run("--setup=agent-browser")
    assert code == 0 and out["written"] == [] and prefs(root) == before
    assert s.installs == [] and s.browsers == [] and len(p.asked) == asked
    assert bk(out, "agent-browser")["configured"] is True


def test_setup_partial_binary_present_skips_install_but_smokes_and_persists(run, sysm, ask, root):
    s = sysm(version=PIN)
    p = ask()
    run("--setup=agent-browser")
    assert s.installs == [] and s.browsers and len(p.asked) == 1 and prefs(root)


def test_setup_wrong_version_reinstalls_pinned(run, sysm, ask, root):
    s = sysm(version="0.44.0")
    ask()
    run("--setup=agent-browser")
    assert s.installs[0] == ["npm", "install", "-g", f"agent-browser@{PIN}"] and s.version == PIN


def test_setup_declined_install_changes_nothing(run, sysm, ask, root):
    s = sysm(version=None)
    ask(False)
    code, out, _ = run("--setup=agent-browser")
    assert code == 1 and out["errors"][0]["reason"] == "agent-browser-not-configured" and out["errors"][0]["hint"]
    assert s.installs == [] and prefs(root) is None


def test_setup_install_failure_leaves_no_partial_config(run, sysm, ask, root):
    sysm(version=None, install_fail=True)
    ask()
    code, out, _ = run("--setup=agent-browser")
    assert code == 1 and out["errors"][0]["reason"] == "setup-failed" and "EACCES" in out["errors"][0]["detail"]
    assert prefs(root) is None


def test_setup_smoke_failure_leaves_no_partial_config(run, sysm, ask, root):
    sysm(version=PIN, smoke_ok=False)
    ask()
    code, out, _ = run("--setup=agent-browser")
    assert code == 1 and out["errors"][0]["reason"] == "smoke-failed" and prefs(root) is None


def test_setup_declined_write_persists_nothing(run, sysm, ask, root):
    sysm(version=PIN)
    ask(False)
    code, out, _ = run("--setup=agent-browser")
    assert code == 1 and out["errors"][0]["reason"] == "agent-browser-not-configured" and prefs(root) is None


def test_setup_browseros_probes_then_persists_after_confirm(run, ask, root):
    with Stub() as s:
        p = ask()
        code, out, _ = run("--setup=browseros", env={"BROWSEROS_MCP_URL": s.url})
        assert code == 0 and out["written"] == [PREFS] and prefs(root) == f"## Integrations\n- browseros: {s.url}\n"
        assert len(p.asked) == 2
        again = run("--setup=browseros", env={"BROWSEROS_MCP_URL": s.url})[1]
        assert again["written"] == [] and bk(again, "browseros")["configured"] is True


def test_setup_browseros_unreachable_persists_nothing(run, ask, root):
    ask()
    code, out, _ = run("--setup=browseros", env={"BROWSEROS_MCP_URL": "http://127.0.0.1:9/mcp"})
    assert code == 1 and out["errors"][0]["reason"] == "browseros-unavailable" and prefs(root) is None


def test_setup_browseros_not_running_declined_probe(run, ask, root):
    ask(False)
    code, out, _ = run("--setup=browseros", env={"BROWSEROS_MCP_URL": "http://127.0.0.1:9/mcp"})
    assert out["errors"][0]["reason"] == "browseros-not-configured" and prefs(root) is None


def test_setup_rejects_unknown_target(run):
    for bad in ("download-html", "auto", "firefox"):
        code, out, _ = run(f"--setup={bad}")
        assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


# -- unattended --


def test_unattended_setup_never_installs_and_returns_not_configured_with_hint(run, sysm, ask, root):
    s = sysm(version=None)
    p = ask(interactive=False)
    code, out, _ = run("--setup=agent-browser", env={"GILBERTO_UNATTENDED": "1"})
    e = out["errors"][0]
    assert code == 1 and e["code"] == "provider" and e["reason"] == "agent-browser-not-configured"
    assert "npm install -g agent-browser@" in e["hint"] and e["missing"] == ["binary", "preference"]
    assert s.installs == [] and p.asked == [] and prefs(root) is None


def test_unattended_fetch_on_unconfigured_backend_returns_not_configured(mod, run, sysm, ask, backends, root):
    s = sysm(version=None)
    ask(interactive=False)
    mod.ensure = setup.ensure
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=("x", "x"))
    code, out, _ = run(f"--url={URL}", env={"GILBERTO_UNATTENDED": "1"})
    assert code == 1 and out["errors"][0]["reason"] == "agent-browser-not-configured" and out["errors"][0]["hint"]
    assert calls == ["download-html"] and s.installs == [] and os.listdir(root / "_ingest") == []


def test_unattended_browseros_not_configured_hint(mod, run, ask, backends):
    ask(interactive=False)
    mod.ensure = setup.ensure
    calls = backends(browseros=("x", "x"))
    _, out, _ = run(f"--url={URL}", "--needs-login", env={"GILBERTO_UNATTENDED": "1"})
    assert out["errors"][0]["reason"] == "browseros-not-configured" and calls == []


def test_unconfigured_fetch_does_not_hit_the_mcp_probe_when_preference_present(mod, run, ask, backends, root):
    """Configured-but-unreachable BrowserOS must surface as browseros-unavailable (adapter), not not-configured."""
    ask(interactive=False)
    mod.ensure = setup.ensure
    record(root, "## Integrations\n- browseros: http://127.0.0.1:9/mcp\n")
    calls = backends(browseros=ConnectorError("provider", reason="browseros-unavailable"))
    _, out, _ = run(f"--url={URL}", "--needs-login")
    assert out["errors"][0]["reason"] == "browseros-unavailable" and calls == ["browseros"]


def test_ac9_auto_uses_configured_backend_without_reinstall(mod, run, sysm, ask, backends, root):
    s = sysm(version=PIN)
    p = ask(interactive=False)
    mod.ensure = setup.ensure
    record(root, f"## Integrations\n- agent-browser: {PIN}\n")
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=("SPA", "body\n"))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and calls == ["download-html", "agent-browser"] and s.installs == [] and p.asked == []
    assert frontmatter.parse((root / out["written"][0]).read_text())[0]["fetched-by"] == "agent-browser"


def test_interactive_fetch_offers_setup_then_proceeds(mod, run, sysm, ask, backends, root):
    s = sysm(version=None)
    p = ask()
    mod.ensure = setup.ensure
    calls = backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=("SPA", "body\n"))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and calls == ["download-html", "agent-browser"] and len(p.asked) == 2 and s.installs
    assert out["written"] == ["_ingest/spa.md"] and PIN in prefs(root)


def test_interactive_fetch_declined_setup_is_not_configured(mod, run, sysm, ask, backends, root):
    s = sysm(version=None)
    ask(False)
    mod.ensure = setup.ensure
    backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=("x", "x"))
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and out["errors"][0]["reason"] == "agent-browser-not-configured" and s.installs == []


# -- the preferences writer --


def test_persist_creates_file_and_section(tmp_path):
    assert setup.persist(str(tmp_path), "agent-browser", PIN) is True
    assert (tmp_path / PREFS).read_text() == f"## Integrations\n- agent-browser: {PIN}\n"


def test_persist_appends_section_keeping_other_content(tmp_path):
    record(tmp_path, "# Prefs\n\n## Style\n- terse\n")
    setup.persist(str(tmp_path), "browseros", "http://127.0.0.1:9200/mcp")
    assert prefs(tmp_path) == "# Prefs\n\n## Style\n- terse\n\n## Integrations\n- browseros: http://127.0.0.1:9200/mcp\n"


def test_persist_inserts_inside_existing_section_before_next_heading(tmp_path):
    record(tmp_path, "## Integrations\n- youtube: default\n\n## Other\n- x\n")
    setup.persist(str(tmp_path), "agent-browser", PIN)
    assert prefs(tmp_path) == f"## Integrations\n- youtube: default\n- agent-browser: {PIN}\n\n## Other\n- x\n"


def test_persist_updates_changed_value_and_is_idempotent(tmp_path):
    record(tmp_path, "## Integrations\n- agent-browser: 0.44.0\n- youtube: default\n")
    assert setup.persist(str(tmp_path), "agent-browser", PIN) is True
    assert prefs(tmp_path) == f"## Integrations\n- agent-browser: {PIN}\n- youtube: default\n"
    assert setup.persist(str(tmp_path), "agent-browser", PIN) is False


def test_persisted_line_is_readable_by_the_core_integrations_resolver(tmp_path):
    from _lib import integrations

    setup.persist(str(tmp_path), "agent-browser", PIN)
    assert integrations._preferences(str(tmp_path), "agent-browser") == PIN


def test_persist_ignores_the_same_key_in_other_sections(tmp_path):
    record(tmp_path, "## Notes\n- agent-browser: keep me\n")
    setup.persist(str(tmp_path), "agent-browser", PIN)
    assert "- agent-browser: keep me" in prefs(tmp_path) and prefs(tmp_path).endswith(f"## Integrations\n- agent-browser: {PIN}\n")


def test_prompts_go_to_stderr_and_default_declines(monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("y\n"))
    assert setup.confirm("ok?") is True
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))
    assert setup.confirm("ok?") is False
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert setup.confirm("ok?") is False
    cap = capsys.readouterr()
    assert cap.out == "" and "ok?" in cap.err


def test_non_tty_stdin_is_not_interactive(monkeypatch):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO())
    assert setup.interactive({}) is False
    monkeypatch.setattr("sys.stdin", type("T", (io.StringIO,), {"isatty": lambda self: True})())
    assert setup.interactive({}) is True
    assert setup.interactive({"GILBERTO_UNATTENDED": "1"}) is False
