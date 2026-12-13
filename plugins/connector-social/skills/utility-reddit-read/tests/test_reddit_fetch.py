import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SOURCES = Path("anatomy/playbooks/work/sources")
STATE = SOURCES / "reddit/_state.json"
URL = "https://www.reddit.com/r/Python/comments/1abc2d/a_slug/?utm_source=share"
TOKEN = (200, {"access_token": "synthetic-token", "token_type": "bearer"})
CONTENT = {"id": "1abc2d", "subreddit": "Python", "removed_by_category": None,
           "title": "synthetic-title", "author": "synthetic-author", "selftext": "synthetic-body"}
FOUND = (200, {"data": {"children": [{"kind": "t3", "data": CONTENT}]}})

# Fetch launches the installed reader in a child interpreter. Replace only HTTPS.
STUB = """import http.client, json, os
from pathlib import Path

replies = iter(json.loads(os.environ["REPLIES"]))

class Connection:
    def __init__(self, host, timeout=None):
        self.host = host
    def request(self, method, path, body=None, headers=None):
        with (Path.home() / "calls").open("a") as log:
            print(json.dumps([self.host, method, path, body]), file=log)
        assert "synthetic-id" not in json.dumps(headers).replace("synthetic-id:synthetic-work", "")
    def getresponse(self):
        self.status, self.data = next(replies)
        return self
    def read(self, amt=None):
        return json.dumps(self.data).encode()
    def close(self):
        pass

http.client.HTTPSConnection = Connection
"""


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / SOURCES).mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-social | enabled |\n")
    (root / SOURCES / "reddit.md").write_text(f"```yaml\n\"{URL}\":\n  provider: reddit\n  profile: work\n```\n")
    (root / "anatomy/preferences.md").write_text("## Integrations\nreddit: home\n")
    profiles = root / "anatomy/integrations/reddit"
    profiles.mkdir(parents=True)
    secrets = tmp_path / ".config/gilberto/secrets/reddit"
    secrets.mkdir(parents=True)
    for name in ("work", "home"):
        (profiles / f"{name}.md").write_text(
            f"---\nprovider: reddit\nprofile: {name}\nsecret: keychain:gilberto/reddit/{name}\n"
            "accounts: [research_user]\nscopes: [read]\n---\n"
        )
        key = secrets / f"{name}.env"
        key.write_text(f'GILBERTO_SECRET="synthetic-id:synthetic-{name}"\n')
        key.chmod(0o600)

    ignore = shutil.ignore_patterns("tests", "__pycache__")
    for skill in ("_lib", "gilberto-capability-fetch"):
        shutil.copytree(PLUGINS / "gilberto-core/skills" / skill, tmp_path / "core/skills" / skill, ignore=ignore)
    plugin = tmp_path / "social"
    shutil.copytree(PLUGINS / "connector-social", plugin, ignore=ignore)
    registry = tmp_path / ".claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"connector-social@gilberto": [{"installPath": str(plugin)}]}}))
    (tmp_path / "sitecustomize.py").write_text(STUB)
    return root


def snapshot(vault):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in vault.rglob("*") if p.is_file()}


def fetch(vault, *replies, error=None, calls=None, unattended="1"):
    home = vault.parent
    log = home / "calls"
    log.write_text("")
    env = {"HOME": str(home), "PATH": str(home), "PYTHONPATH": str(home), "GILBERTO_ROOT": str(vault),
           "REPLIES": json.dumps(replies)}
    if unattended:
        env["GILBERTO_UNATTENDED"] = unattended
    result = subprocess.run(
        [sys.executable, home / "core/skills/gilberto-capability-fetch/script.py", "--source=reddit"],
        env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=30,
    )
    for text in (result.stdout, result.stderr, log.read_text()):
        for sentinel in ("synthetic-token", "synthetic-title", "synthetic-author", "synthetic-body", "synthetic-work"):
            assert sentinel not in text
    for data, _ in snapshot(vault).values():
        for sentinel in (b"synthetic-token", b"synthetic-title", b"synthetic-author", b"synthetic-body", b"synthetic-work"):
            assert sentinel not in data
    requests = [json.loads(line) for line in log.read_text().splitlines()]
    assert all(r[1] in ("GET", "POST") for r in requests), "zero external writes: only the token POST and GET lookups"
    assert [r for r in requests if r[1] == "POST"] in ([], [["www.reddit.com", "POST", "/api/v1/access_token", "grant_type=client_credentials"]])
    assert calls is None or len(requests) == calls
    assert result.returncode == int(bool(error)), (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    if error:
        assert not out["written"] and not out["skipped"]
        failure, = out["errors"]
        assert failure["code"] == "UTILITY_ERROR" and failure["utility_code"] == error
    else:
        assert not out["errors"]
    return out


def test_capture_annotate_and_repeat_preserve_edits(vault):
    out = fetch(vault, TOKEN, FOUND, calls=2)
    path, = out["written"]
    note = vault / path
    text = note.read_text()
    assert f"<{URL}>" in text and 'source_profile: "reddit:work"' in text and "## Notes" in text and "r/python · 1abc2d" in text
    assert set((vault / "_ingest").iterdir()) == {note}
    note.write_text(text + "my research notes\n")
    before = snapshot(vault)
    replay = fetch(vault, TOKEN, FOUND)
    assert not replay["written"] and replay["skipped"] == [{"path": path, "reason": "already-fetched"}]
    assert snapshot(vault) == before
    assert "synthetic" not in (vault / STATE).read_text()


def test_attended_run_captures_too(vault):
    assert len(fetch(vault, TOKEN, FOUND, unattended="")["written"]) == 1


@pytest.mark.parametrize("replies,code", [
    ((TOKEN, (200, {"data": {"children": []}})), "not-found"),
    ((TOKEN, (200, {"data": {"children": [{"kind": "t3", "data": {**CONTENT, "removed_by_category": "moderator"}}]}})), "not-found"),
    ((TOKEN, (404, {})), "not-found"),
    ((TOKEN, (200, {"data": {"children": [{"kind": "t3", "data": {**CONTENT, "id": "other1"}}]}})), "provider"),
    ((TOKEN, (200, {"data": {"children": [{"kind": "t3", "data": {**CONTENT, "subreddit": "other"}}]}})), "provider"),
    ((TOKEN, (302, {})), "provider"),
    ((TOKEN, (401, {})), "auth"),
    (((401, {}),), "auth"),
    (((200, {"error": "invalid_grant"}),), "auth"),
    ((TOKEN, (429, {}), (429, {}), (429, {})), "rate-limit"),
])
def test_failed_read_leaves_vault_untouched(vault, replies, code):
    before = snapshot(vault)
    fetch(vault, *replies, error=code)
    assert snapshot(vault) == before


def test_failure_after_capture_preserves_notes_and_state(vault):
    path, = fetch(vault, TOKEN, FOUND)["written"]
    (vault / path).write_text((vault / path).read_text() + "kept\n")
    before = snapshot(vault)
    fetch(vault, TOKEN, (404, {}), error="not-found")
    assert snapshot(vault) == before


def test_unsupported_link_never_touches_network(vault):
    (vault / SOURCES / "reddit.md").write_text(
        "```yaml\n\"https://www.reddit.com/r/python/s/AbCdEf\":\n  provider: reddit\n  profile: work\n```\n")
    before = snapshot(vault)
    fetch(vault, error="provider", calls=0)
    assert snapshot(vault) == before


def test_missing_secret_never_reads_or_switches_profile(vault):
    (vault.parent / ".config/gilberto/secrets/reddit/work.env").unlink()
    before = snapshot(vault)
    fetch(vault, error="profile-unresolved", calls=0)
    assert snapshot(vault) == before


def test_unresolved_profile_never_reads(vault):
    (vault / "anatomy/integrations/reddit/work.md").unlink()
    before = snapshot(vault)
    fetch(vault, error="profile-unresolved", calls=0)
    assert snapshot(vault) == before
