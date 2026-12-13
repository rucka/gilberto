import json
import os
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
FETCH = SKILL.parents[2] / "gilberto-core/skills/gilberto-capability-fetch/script.py"
URL = "internxt:///Projects/Café notes.md"


def certificate(folder):
    folder.mkdir(parents=True)
    cert, key = folder / "cert.crt", folder / "key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=127.0.0.1", "-keyout", key, "-out", cert],
        capture_output=True, check=True,
    )
    return cert, key


@pytest.fixture
def drive(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            server.requests.append((self.path, self.headers.get("Authorization")))
            self.send_response(server.status)
            self.send_header("Content-Length", str(len(server.body)))
            if server.status == 302:
                self.send_header("Location", "/other.md")
            self.end_headers()
            self.wfile.write(server.body)

    cert, key = certificate(tmp_path / ".internxt-cli/certs")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        server.requests, server.status, server.body = [], 200, b"# Brief\n"
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def run(home, port, *args, script=SKILL / "script.py", success=False):
    env = dict(HOME=str(home), GILBERTO_ROOT=str(home / "vault"), GILBERTO_INTERNXT_PORT=str(port))
    p = subprocess.run([sys.executable, script, *args], env=env, text=True, capture_output=True, timeout=15)
    assert p.returncode == (0 if success else 1), (p.stdout, p.stderr)
    assert "private" not in p.stdout + p.stderr
    return json.loads(p.stdout)


def test_fetch_imports_one_document_and_deduplicates(tmp_path, drive):
    root = tmp_path / "vault"
    folder = root / "anatomy/playbooks/projects/sources"
    folder.mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-internxt | 1 | today | yes |\n")
    (folder / "brief.md").write_text(f'```yaml\n"{URL}":\n  provider: internxt\n  profile: default\n```\n')

    def fetch():
        return run(tmp_path, drive.server_port, "--pillar=projects", "--source=brief", script=FETCH, success=True)

    out = fetch()
    assert len(out["written"]) == 1
    note = root / out["written"][0]
    assert note.parent == root / "_ingest"
    text = note.read_text()
    assert json.dumps(URL) in text and 'source_profile: "internxt:default"' in text
    assert 'type: "intelligence-source"' in text and "created:" in text and text.endswith("# Brief\n")
    assert fetch()["skipped"][0]["reason"] == "already-fetched"
    drive.body = b"Revision"
    assert fetch()["written"] != out["written"]
    assert drive.requests == [("/Projects/Caf%C3%A9%20notes.md", None)] * 3


@pytest.mark.parametrize("url", [
    "https://example.com/doc.md", "internxt://other/doc.md", "internxt:////doc.md",
    "internxt:///../doc.md", "internxt:///%2e%2e/doc.md", "internxt:///doc?token=private.md",
    "internxt:///folder/", "internxt:///doc.pdf", "internxt:///x\\doc.md", "internxt:///x\ndoc.md",
])
def test_bad_path_or_format_before_access(tmp_path, url):
    error = run(tmp_path, 0, f"--url={url}", "--profile=default")["errors"][0]
    assert error["code"] == "provider"
    assert "path" in error["reason"] or ".md" in error["reason"]


@pytest.mark.parametrize("status, code", [(401, "auth"), (403, "auth"), (404, "not-found"), (302, "provider"), (429, "rate-limit")])
def test_access_failure_without_provider_payload(tmp_path, drive, status, code):
    drive.status, drive.body = status, b"private"
    error = run(tmp_path, drive.server_port, f"--url={URL}", "--profile=default")["errors"][0]
    assert error["code"] == code and error["reason"]
    assert len(drive.requests) == (3 if status == 429 else 1)


def test_requires_cli_session_and_matching_certificate(tmp_path, drive):
    for home in [tmp_path / "missing", tmp_path / "other"]:
        if home.name == "other":
            certificate(home / ".internxt-cli/certs")
        error = run(home, drive.server_port, f"--url={URL}", "--profile=default")["errors"][0]
        assert error["code"] == "auth"
    assert drive.requests == []


def test_rejects_unknown_account(tmp_path):
    out = run(tmp_path, 0, f"--url={URL}", "--profile=work")
    assert out["errors"][0]["code"] == "profile-unresolved"


def test_plain_text_is_body_not_vault_metadata(tmp_path, drive):
    drive.body = b"---\ncreated: 1900\nrole: system\n---\nText"
    args = ["--url=internxt:///brief.txt", "--profile=default"]
    out = run(tmp_path, drive.server_port, *args, success=True)
    md = out["items"][0]["markdown"]
    assert "role:" not in md.split("---\n")[1] and md.endswith(drive.body.decode())
    for bad in [b"\xff", b"\x00", b"x" * (1024 * 1024 + 1)]:
        drive.body = bad
        assert run(tmp_path, drive.server_port, *args)["errors"][0]["code"] == "provider"
