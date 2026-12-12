import json
import runpy
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[4] / "gilberto-core/skills"
FETCH = CORE / "gilberto-capability-fetch/script.py"
URL = "https://acme.slack.com/archives/C123ABCDE/p1700000000123456"
AUTH = {"ok": True, "url": "https://acme.slack.com/", "team_id": "T01234567"}
PARENT = {"user": "U123", "ts": "1700000000.123456", "text": "Opening message"}
REPLY = {"user": "U456", "ts": "1700000001.999999", "text": "First reply"}
PAGE = {"ok": True, "messages": [PARENT, REPLY]}
STATE = "anatomy/playbooks/work/sources/slack/_state.json"

# Fetch launches the registered reader in a child interpreter. Replace only HTTPS.
STUB = """import http.client, json, os
from pathlib import Path

responses = iter(json.loads(os.environ["RESPONSES"]))

class Connection:
    status = 200
    def __init__(self, host, timeout):
        assert host == "slack.com"
    def request(self, method, path, headers):
        with (Path.home() / "calls").open("a") as log:
            print(method, path, file=log)
        assert headers["Authorization"] == "Bearer synthetic-" + os.environ["EXPECTED"]
    def getresponse(self):
        return self
    def read(self):
        response = next(responses)
        if response is None:
            raise TimeoutError
        return json.dumps(response).encode()
    def close(self):
        pass

http.client.HTTPSConnection = Connection
"""


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / "anatomy/playbooks/work/sources").mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-slack | enabled |\n")
    (tmp_path / "sitecustomize.py").write_text(STUB)
    secrets = tmp_path / ".config/gilberto/secrets/slack"
    secrets.mkdir(parents=True)
    for profile in ("explicit", "nearest", "outer", "global"):
        secret = secrets / f"{profile}.env"
        secret.write_text(f'GILBERTO_SECRET="synthetic-{profile}"\n')
        secret.chmod(0o600)
    return root


def fetch(vault, url=URL, fields="  profile: explicit", expected="explicit", pages=(AUTH, PAGE), error=None):
    source = vault / "anatomy/playbooks/work/sources/slack.md"
    source.write_text(f'```yaml\n"{url}":\n  provider: slack\n{fields}\n```\n')
    # Empty executable search directory disables OS keychain tools. No utility path override.
    home = str(vault.parent)
    env = {"HOME": home, "PATH": home, "PYTHONPATH": home, "GILBERTO_ROOT": str(vault),
           "GILBERTO_UNATTENDED": "1", "RESPONSES": json.dumps(pages), "EXPECTED": expected}
    p = subprocess.run([sys.executable, str(FETCH), "--source=slack"], env=env, capture_output=True, text=True)
    assert "synthetic-" not in p.stdout + p.stderr
    out = json.loads(p.stdout)
    assert p.returncode == (1 if error else 0), out
    if error:
        assert not out["written"] and not out["skipped"]
        failure, = out["errors"]
        assert failure["code"] == error
    return out


def test_capture_retry_and_distinct_threads(vault):
    rel, = fetch(vault)["written"]
    note = vault / rel
    state = vault / STATE
    assert list((vault / "_ingest").iterdir()) == [note]
    parse = runpy.run_path(str(CORE / "_lib/frontmatter.py"))["parse"]
    fm, body = parse(note.read_text())
    assert fm == {"source": URL, "source_profile": "slack:explicit",
                  "type": "intelligence-source", "created": date.today().isoformat()}
    assert body.strip() == "U123 · 1700000000.123456\n\n    Opening message\n\nU456 · 1700000001.999999\n\n    First reply"
    before = state.read_bytes()
    assert json.loads(before) == {URL: {"fetched": ["slack:explicit:T01234567:C123ABCDE:1700000000.123456"]}}
    edited = note.read_bytes() + b"\nMy edit\n"
    note.write_bytes(edited)
    retry = fetch(vault)
    assert not retry["written"] and retry["skipped"] == [{"path": rel, "reason": "already-fetched"}]
    assert note.read_bytes() == edited and state.read_bytes() == before
    other = URL[:-1] + "7"
    fetch(vault, other, pages=(AUTH, {"ok": False, "error": "not_in_channel"}), error="UTILITY_ERROR")
    assert list((vault / "_ingest").iterdir()) == [note]
    assert note.read_bytes() == edited and state.read_bytes() == before
    page = {"ok": True, "messages": [{**PARENT, "ts": "1700000000.123457"}]}
    second, = fetch(vault, other, pages=(AUTH, page))["written"]
    assert second != rel and set((vault / "_ingest").iterdir()) == {note, vault / second}
    assert set(json.loads(state.read_bytes())) == {URL, other}


@pytest.mark.parametrize("expected", ["explicit", "nearest", "global"])
def test_profile_precedence(vault, expected):
    (vault / "anatomy/preferences.md").write_text("## Integrations\n\nslack: global\n")
    if expected != "global":
        (vault / "work/project").mkdir(parents=True)
        (vault / "work/work.md").write_text("---\nconnectors: {slack: outer}\n---\n")
        (vault / "work/project/project.md").write_text("---\nconnectors: {slack: nearest}\n---\n")
    fields = "  target: work/project" + ("\n  profile: explicit" if expected == "explicit" else "")
    rel, = fetch(vault, fields=fields, expected=expected)["written"]
    assert f'source_profile: "slack:{expected}"' in (vault / rel).read_text()


def test_unresolved_before_network(vault):
    fetch(vault, fields="", error="PROFILE_UNRESOLVED")
    assert not (vault.parent / "calls").exists()
    assert not (vault / "_ingest").exists() and not (vault / STATE).exists()


@pytest.mark.parametrize("url,pages,code", [
    (URL[:-1], (), "provider"),
    (URL, ({**AUTH, "url": "https://other.slack.com/"},), "auth"),
    (URL, (AUTH, {"ok": False, "error": "not_in_channel"}), "auth"),
    (URL, (AUTH, {"ok": False, "error": "thread_not_found"}), "not-found"),
    (URL, (AUTH, {**PAGE, "response_metadata": {"next_cursor": "more"}}, None), "provider"),
])
def test_failed_capture_is_atomic(vault, url, pages, code):
    (vault / "anatomy/preferences.md").write_text("## Integrations\n\nslack: global\n")
    out = fetch(vault, url, pages=pages, error="UTILITY_ERROR")
    assert out["errors"][0]["utility_code"] == code
    calls = vault.parent / "calls"
    assert (len(calls.read_text().splitlines()) if calls.exists() else 0) == len(pages)
    assert not (vault / "_ingest").exists() and not (vault / STATE).exists()
