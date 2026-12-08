import json
import os

import pytest
from bw_helpers import URL, Resp, core_proc

from _browser import download_html, proc
from _lib import frontmatter
from _lib.connector import ConnectorError
from _lib.result import MechanicError

BODY = "First paragraph of the post.\n\nSecond paragraph.\n"


def out_files(root):
    return sorted(f for f in os.listdir(root / "_ingest") if f.endswith(".md"))


def read(root, name):
    return frontmatter.parse((root / "_ingest" / name).read_text())


def test_ac1_output_has_download_html_frontmatter_plus_fetched_by(run, root, backends):
    backends(download_html=("Slow Mornings", BODY))
    code, out, _ = run(f"--url={URL}")
    assert code == 0 and out["status"] == "ok" and out["errors"] == [] and out["skipped"] == []
    assert out["written"] == ["_ingest/slow-mornings.md"]
    fm, body = read(root, "slow-mornings.md")
    assert list(fm) == ["type", "topics", "source", "title", "created", "updated", "fetched-by"]
    assert fm["type"] == "intelligence-source" and fm["topics"] == [] and fm["source"] == URL
    assert fm["title"] == "Slow Mornings" and fm["fetched-by"] == "download-html"
    assert body == BODY


def test_ac2_auto_static_article_runs_download_html_only(run, backends):
    calls = backends(download_html=("T", BODY), agent_browser=("X", "x"), browseros=("X", "x"))
    run(f"--url={URL}")
    assert calls == ["download-html"]


def test_slug_falls_back_to_host_and_path_without_title(run, root, backends):
    backends(download_html=("", BODY))
    _, out, _ = run(f"--url={URL}")
    assert out["written"] == ["_ingest/blog-example-com-posts-slow-mornings.md"]
    assert read(root, out["written"][0].split("/")[1])[0]["title"] == "blog-example-com-posts-slow-mornings"


def test_slug_collision_other_source_gets_suffix(run, root, backends):
    backends(download_html=("Same Title", BODY))
    run("--url=https://a.example.com/x")
    _, out, _ = run("--url=https://b.example.com/y")
    assert out["written"] == ["_ingest/same-title-2.md"]
    assert out_files(root) == ["same-title-2.md", "same-title.md"]


def test_ac5_existing_output_skipped_without_any_backend(run, root, backends):
    calls = backends(download_html=("Slow Mornings", BODY))
    run(f"--url={URL}")
    calls.clear()
    code, out, err = run(f"--url={URL}")
    assert code == 0 and out["status"] == "skipped" and out["written"] == [] and out["skipped"] == ["_ingest/slow-mornings.md"]
    assert "skipped (idempotent)" in err and calls == []


def test_ac5_force_rewrites_keeping_created_and_name(run, root, backends):
    backends(download_html=("Slow Mornings", BODY))
    run(f"--url={URL}")
    p = root / "_ingest" / "slow-mornings.md"
    p.write_text(p.read_text().replace(frontmatter.parse(p.read_text())[0]["created"], "2020-01-01"))
    backends(download_html=("Renamed Title", "new body\n"))
    code, out, _ = run(f"--url={URL}", "--force")
    assert code == 0 and out["written"] == ["_ingest/slow-mornings.md"]
    fm, body = read(root, "slow-mornings.md")
    assert fm["created"] == "2020-01-01" and fm["title"] == "Renamed Title" and body == "new body\n"
    assert out_files(root) == ["slow-mornings.md"]


@pytest.mark.parametrize("exc,code", [
    (ConnectorError("not-found", status=404), "not-found"),
    (ConnectorError("rate-limit", status=429), "rate-limit"),
    (ConnectorError("provider", reason="boom"), "provider"),
])
def test_ac6_backend_failures_carry_connector_codes_and_write_nothing(run, root, backends, exc, code):
    backends(download_html=exc)
    rc, out, _ = run(f"--url={URL}")
    assert rc == 1 and out["status"] == "error" and out["written"] == [] and out["errors"][0]["code"] == code
    assert out_files(root) == []


def test_ac6_stdout_is_one_json_object_with_the_contract_keys(run, backends):
    backends(download_html=("T", BODY))
    _, out, _ = run(f"--url={URL}")
    assert set(out) == {"status", "written", "skipped", "errors"}


@pytest.mark.parametrize("bad", ["ftp://example.com/x", "not a url", "https://u:p@example.com/", "file:///etc/passwd"])
def test_bad_url_is_invalid_url_before_any_backend(run, root, backends, bad):
    calls = backends(download_html=("T", BODY))
    code, out, _ = run(f"--url={bad}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_URL" and calls == [] and out_files(root) == []


@pytest.mark.parametrize("argv", [[], ["--url=" + URL, "--backend=firefox"], ["--url=" + URL, "--needs-login", "--backend=download-html"], ["--url=" + URL, "--needs-login", "--backend=agent-browser"]])
def test_bad_args_invalid_args(run, backends, argv):
    calls = backends(download_html=("T", BODY))
    code, out, _ = run(*argv)
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS" and calls == []


def test_missing_ingest_dir_and_root(run, tmp_path):
    (tmp_path / "bare").mkdir()
    assert run(f"--url={URL}", env_root=tmp_path / "bare")[1]["errors"][0]["code"] == "PATH_NOT_FOUND"
    assert run(f"--url={URL}", env_root=tmp_path / "nope")[1]["errors"][0]["code"] == "INVALID_PATH"


def test_empty_everywhere_is_no_content(run, root, backends):
    backends(download_html=MechanicError("NO_CONTENT", url=URL), agent_browser=MechanicError("NO_CONTENT", url=URL))
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and out["errors"][0]["code"] == "NO_CONTENT" and out_files(root) == []


def test_write_failure_is_write_failed(run, root, backends, mod, monkeypatch):
    backends(download_html=("T", BODY))

    def boom(path, data):
        raise OSError("disk full")

    monkeypatch.setattr(mod, "atomic_write", boom)
    code, out, _ = run(f"--url={URL}")
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and out_files(root) == []


# -- the real core utility behind the adapter: its real success and error shapes, only the network stubbed --


def test_adapter_real_core_success(monkeypatch):
    monkeypatch.setattr(proc, "run", core_proc(lambda req, timeout: Resp()))
    title, body = download_html.fetch(URL, {})
    assert title and "NAVHOME" not in body and body.strip()


@pytest.mark.parametrize("status,code", [(401, "auth"), (403, "auth"), (404, "not-found"), (410, "not-found"), (429, "rate-limit"), (500, "provider"), (503, "provider")])
def test_adapter_real_core_http_status_mapping(monkeypatch, status, code):
    monkeypatch.setattr(proc, "run", core_proc(lambda req, timeout: Resp(status=status)))
    with pytest.raises(ConnectorError) as e:
        download_html.fetch(URL, {})
    assert e.value.code == code


def test_adapter_real_core_http_error_exception_shape(monkeypatch):
    import urllib.error

    def opener(req, timeout):
        raise urllib.error.HTTPError(URL, 403, "Forbidden", {}, None)

    monkeypatch.setattr(proc, "run", core_proc(opener))
    with pytest.raises(ConnectorError) as e:
        download_html.fetch(URL, {})
    assert e.value.code == "auth" and e.value.extra["status"] == 403


def test_adapter_real_core_empty_page_is_no_content(monkeypatch):
    monkeypatch.setattr(proc, "run", core_proc(lambda req, timeout: Resp(body=b"<html><body><div id='root'></div><script>x()</script></body></html>")))
    with pytest.raises(MechanicError) as e:
        download_html.fetch(URL, {})
    assert e.value.code == "NO_CONTENT"


def test_adapter_real_core_non_html_is_provider(monkeypatch):
    monkeypatch.setattr(proc, "run", core_proc(lambda req, timeout: Resp(body=b"{}", ctype="application/json")))
    with pytest.raises(ConnectorError) as e:
        download_html.fetch(URL, {})
    assert e.value.code == "provider"


def test_adapter_real_core_private_address_is_invalid_url():
    import bw_helpers as h

    def run(argv, timeout, env=None):
        import contextlib, io, importlib.util

        spec = importlib.util.spec_from_file_location("core_dl2", h.CORE / "utility-download-html" / "script.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m._resolve = lambda host: ["127.0.0.1"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = m.main(argv[2:], env)
        return code, buf.getvalue(), ""

    import _browser.proc as p

    orig = p.run
    p.run = run
    try:
        with pytest.raises(MechanicError) as e:
            download_html.fetch("https://intranet.example.com/", {})
    finally:
        p.run = orig
    assert e.value.code == "INVALID_URL"


def test_adapter_unreadable_output_is_provider(monkeypatch):
    monkeypatch.setattr(proc, "run", lambda argv, timeout, env=None: (1, "garbage", ""))
    with pytest.raises(ConnectorError) as e:
        download_html.fetch(URL, {})
    assert e.value.code == "provider"


def test_adapter_runs_in_private_temp_vault_never_the_real_one(monkeypatch, root):
    seen = {}

    def run(argv, timeout, env=None):
        seen.update(env=env, argv=argv, timeout=timeout)
        return 1, json.dumps({"status": "error", "errors": [{"code": "NO_CONTENT"}]}), ""

    monkeypatch.setattr(proc, "run", run)
    with pytest.raises(MechanicError):
        download_html.fetch(URL, {"GILBERTO_ROOT": str(root), "X": "1"})
    assert seen["env"]["GILBERTO_ROOT"] != str(root) and seen["env"]["X"] == "1" and seen["timeout"] < 120
    assert not os.path.exists(seen["env"]["GILBERTO_ROOT"])
