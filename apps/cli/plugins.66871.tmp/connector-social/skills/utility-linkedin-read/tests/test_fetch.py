import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SOURCES = Path("anatomy/playbooks/projects/sources")
STATE = SOURCES / "linkedin/_state.json"
PAGE = "urn:li:organization:456"
URN = "urn:li:share:123"
URL = f"https://www.linkedin.com/feed/update/{URN}/"
PRIVATE = "synthetic-private-commentary"
POST = {"id": URN, "author": PAGE, "lifecycleState": "PUBLISHED", "commentary": PRIVATE}

# Fetch launches the installed reader in a child interpreter. Replace only HTTPS.
STUB = """import http.client, json, os
from pathlib import Path

replies = iter(json.loads(os.environ["REPLIES"]))

class Connection:
    def __init__(self, host, timeout):
        assert host == "api.linkedin.com"
    def request(self, method, path, body=None, headers=None):
        with (Path.home() / "calls").open("a") as log:
            print(json.dumps([method, path, body]), file=log)
        assert headers["Authorization"] == "Bearer synthetic-work"
    def getresponse(self):
        self.status, self.data = next(replies)
        return self
    def getheader(self, name, default=None):
        return default
    def read(self):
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
    (root / SOURCES / "linkedin.md").write_text(
        f"```yaml\n{URL}:\n  provider: linkedin\n  profile: work\n```\n"
    )
    (root / "anatomy/preferences.md").write_text("## Integrations\nlinkedin: home\n")
    profiles = root / "anatomy/integrations/linkedin"
    profiles.mkdir(parents=True)
    secrets = tmp_path / ".config/gilberto/secrets/linkedin"
    secrets.mkdir(parents=True)
    for name in ("work", "home"):
        (profiles / f"{name}.md").write_text(
            f"---\nprovider: linkedin\nprofile: {name}\nsecret: keychain:gilberto/linkedin/{name}\n"
            f"accounts: [{PAGE}]\nscopes: [r_organization_social]\n---\n"
        )
        key = secrets / f"{name}.env"
        key.write_text(f'GILBERTO_SECRET="synthetic-{name}"\n')
        key.chmod(0o600)

    # Separate installs prevent discovery through sibling checkout paths.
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


def fetch(vault, *replies, error=None):
    home = vault.parent
    calls = home / "calls"
    calls.write_text("")
    env = {"HOME": str(home), "PATH": str(home), "PYTHONPATH": str(home), "GILBERTO_ROOT": str(vault),
           "GILBERTO_UNATTENDED": "1", "REPLIES": json.dumps(replies)}
    result = subprocess.run(
        [sys.executable, home / "core/skills/gilberto-capability-fetch/script.py", "--source=linkedin"],
        env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
    )
    for text in (result.stdout, result.stderr, calls.read_text()):
        assert "synthetic-" not in text
    assert all(b"synthetic-" not in data for data, _ in snapshot(vault).values())
    requests = [json.loads(line) for line in calls.read_text().splitlines()]
    assert len(requests) == len(replies)
    assert all(r == ["GET", "/rest/posts/urn%3Ali%3Ashare%3A123", None] for r in requests)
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
    out = fetch(vault, (200, POST))
    path, = out["written"]
    note = vault / path
    text = note.read_text()
    assert f"<{URL}>" in text and 'source_profile: "linkedin:work"' in text and "## Notes" in text
    assert PRIVATE not in text and set((vault / "_ingest").iterdir()) == {note}
    note.write_text(text + "my editorial notes\n")
    before = snapshot(vault)
    replay = fetch(vault, (200, POST))
    assert not replay["written"] and replay["skipped"] == [{"path": path, "reason": "already-fetched"}]
    assert snapshot(vault) == before
    assert PRIVATE not in (vault / STATE).read_text()


@pytest.mark.parametrize("replies,code", [
    (((401, {}),), "auth"), (((403, {}),), "auth"), (((404, {}),), "not-found"),
    (((200, {**POST, "lifecycleState": "DRAFT"}),), "provider"),
    (((200, {**POST, "author": "urn:li:organization:789"}),), "provider"),
    (((200, {**POST, "id": "urn:li:share:999"}),), "provider"),
    (((500, {}),), "provider"),
])
def test_failed_read_leaves_vault_untouched(vault, replies, code):
    before = snapshot(vault)
    fetch(vault, *replies, error=code)
    assert snapshot(vault) == before


def test_failure_after_capture_preserves_notes_and_state(vault):
    path, = fetch(vault, (200, POST))["written"]
    (vault / path).write_text((vault / path).read_text() + "kept\n")
    before = snapshot(vault)
    fetch(vault, (403, {}), error="auth")
    assert snapshot(vault) == before


def test_missing_key_never_reads_or_switches_profile(vault):
    (vault.parent / ".config/gilberto/secrets/linkedin/work.env").unlink()
    before = snapshot(vault)
    fetch(vault, error="auth")
    assert snapshot(vault) == before


def test_unresolved_profile_never_reads(vault):
    (vault / "anatomy/integrations/linkedin/work.md").unlink()
    before = snapshot(vault)
    fetch(vault, error="profile-unresolved")
    assert snapshot(vault) == before
