import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SOURCES = Path("anatomy/playbooks/projects/sources")
STATE = SOURCES / "news/_state.json"
SECRETS = Path(".config/gilberto/secrets/email-marketing")
URL = "activecampaign:123"
CAMPAIGN = {"id": "123", "status": "5", "name": "Issue 7", "sdate": "2026-09-10T09:00:00+05:30"}
TOTALS = {"sendAmt": 50, "uniqueOpens": 17, "subscriberClicks": 3, "unsubscribes": 0,
          "totalBounces": None, "recipient": "private@example.org"}

# Intercept HTTPS in the installed reader subprocess. Record no headers.
STUB = """import http.client, json, os
from pathlib import Path

replies = iter(json.loads(os.environ["REPLIES"]))

class Connection:
    def __init__(self, host, timeout):
        self.host = host
    def request(self, method, path, headers):
        with (Path.home() / "calls").open("a") as log:
            print(method, self.host, path, file=log)
        assert headers["Api-Token"] == "synthetic-" + self.host.split(".")[0]
    def getresponse(self):
        self.data = next(replies)
        if self.data == "timeout":
            raise TimeoutError("private@example.org")
        self.status = self.data if isinstance(self.data, int) else 200
        return self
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
    (root / "anatomy/plugins.md").write_text("| connector-email-marketing | enabled |\n")
    profiles = root / "anatomy/integrations/email-marketing"
    profiles.mkdir(parents=True)
    (tmp_path / SECRETS).mkdir(parents=True)
    for profile, alias in (("work", "press"), ("home", "personal")):
        (profiles / f"{profile}.md").write_text(
            f"---\nprovider: email-marketing\nprofile: {profile}\naccounts: [{alias}]\n"
            f"secret: keychain:gilberto/email-marketing/{profile}\nfallback: none\n---\n"
        )
        key = tmp_path / SECRETS / f"{profile}.env"
        secret = {"url": f"https://{alias}.api-us1.com", "key": f"synthetic-{alias}"}
        key.write_text(f"GILBERTO_SECRET={json.dumps(json.dumps(secret))}\n")
        key.chmod(0o600)

    # Separate installs force discovery via the registry and GILBERTO_CORE_SKILLS.
    ignore = shutil.ignore_patterns("tests", "__pycache__")
    for skill in ("_lib", "gilberto-capability-fetch"):
        shutil.copytree(PLUGINS / "gilberto-core/skills" / skill, tmp_path / "core/skills" / skill, ignore=ignore)
    plugin = tmp_path / "marketing"
    shutil.copytree(PLUGINS / "connector-email-marketing", plugin, ignore=ignore)
    registry = tmp_path / ".claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"connector-email-marketing@gilberto": [{"installPath": str(plugin)}]}}))
    (tmp_path / "sitecustomize.py").write_text(STUB)
    return root


def captures(vault):
    paths = [vault / STATE, *(vault / "_ingest").glob("*")]
    return {p: p.read_bytes() for p in paths if p.exists()}


def fetch(vault, *replies, profile="work", alias="press", url=URL, error=None):
    home = vault.parent
    explicit = f"  profile: {profile}\n" if profile else ""
    (vault / SOURCES / "news.md").write_text(
        f'```yaml\n"{url}":\n  provider: email-marketing\n  target: projects/brief\n{explicit}```\n'
    )
    calls = home / "calls"
    calls.write_text("")
    env = dict(HOME=str(home), PATH=str(home), PYTHONPATH=str(home), GILBERTO_ROOT=str(vault),
               GILBERTO_UNATTENDED="1", REPLIES=json.dumps(replies))
    before = captures(vault)
    result = subprocess.run(
        [sys.executable, home / "core/skills/gilberto-capability-fetch/script.py", "--source=news"],
        env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
    )
    after = captures(vault)
    for private in ("synthetic-", "private@example.org", "subscriberClicks"):
        assert private not in result.stdout + result.stderr + calls.read_text()
        assert all(private.encode() not in data for data in after.values())
    get = f"GET {alias}.api-us1.com /api/3/campaigns/123"
    assert calls.read_text().splitlines() == [get if i == 0 else get + "/reportTotals" for i in range(len(replies))]
    assert result.returncode == int(bool(error)), (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    if error:
        assert not out["written"] and not out["skipped"] and after == before
        problem, = out["errors"]
        if error == "PROFILE_UNRESOLVED":
            assert problem["code"] == error
        else:
            assert problem["code"] == "UTILITY_ERROR" and problem["utility_code"] == error
    else:
        assert not out["errors"]
    return out


@pytest.mark.parametrize("name", ["Team update 👩‍💻", "Lettre n°\u00a07"])
def test_unicode_campaign_name(vault, name):
    path, = fetch(vault, {"campaign": CAMPAIGN | {"name": name}}, TOTALS)["written"]
    lines = (vault / path).read_text().splitlines()
    assert f"# {name}" in lines
    assert "- Unique opens: 17" in lines


def test_snapshot_replay_and_account_switch(vault):
    (vault / "anatomy/preferences.md").write_text("## Integrations\nemail-marketing: home\n")
    metadata = {"campaign": CAMPAIGN}
    first, = fetch(vault, metadata, TOTALS)["written"]
    note = vault / first
    before = captures(vault)
    assert set(before) == {note, vault / STATE}
    assert 'source_profile: "email-marketing:work"' in note.read_text()
    assert "Account: press" in note.read_text() and "Unique opens: 17" in note.read_text()
    changed = TOTALS | {"uniqueOpens": 31}
    replay = fetch(vault, metadata, changed)
    assert not replay["written"] and replay["skipped"] == [{"path": first, "reason": "already-fetched"}]
    assert captures(vault) == before

    fetch(vault, metadata, 403, profile=None, alias="personal", error="auth")
    second, = fetch(vault, metadata, changed, profile=None, alias="personal")["written"]
    other = (vault / second).read_text()
    assert 'source_profile: "email-marketing:home"' in other
    assert "Account: personal" in other and "Unique opens: 31" in other
    assert set(captures(vault)) == {note, vault / second, vault / STATE}
    assert note.read_bytes() == before[note]
    ids = json.loads((vault / STATE).read_text())[URL]["fetched"]
    assert len(set(ids)) == len(ids) == 2


def test_folder_overrides_default_with_rate_limit_recovery(vault):
    (vault / "anatomy/preferences.md").write_text("## Integrations\nemail-marketing: home\n")
    folder = vault / "projects/brief"
    folder.mkdir(parents=True)
    (folder / "brief.md").write_text("---\nconnectors: {email-marketing: work}\n---\n")
    path, = fetch(vault, {"campaign": CAMPAIGN}, 429, TOTALS, profile=None)["written"]
    assert 'source_profile: "email-marketing:work"' in (vault / path).read_text()


def test_before_network_access(vault):
    fetch(vault, profile=None, error="PROFILE_UNRESOLVED")
    fetch(vault, url="activecampaign:0", error="provider")
    (vault.parent / SECRETS / "work.env").unlink()
    fetch(vault, error="auth")


@pytest.mark.parametrize("replies,error", [
    ([401], "auth"),
    ([{"campaign": CAMPAIGN | {"status": "0"}}], "provider"),
    ([{"campaign": CAMPAIGN | {"id": "124"}}], "provider"),
    ([{"campaign": CAMPAIGN}, 404], "not-found"),
    ([{"campaign": CAMPAIGN}, 429, 429, 429], "rate-limit"),
    ([{"campaign": CAMPAIGN}, "timeout"], "provider"),
    ([302], "provider"),
])
def test_failed_read(vault, replies, error):
    fetch(vault, *replies, error=error)


def test_truncated_totals_cannot_be_recorded(vault):
    partial = TOTALS.copy()
    del partial["totalBounces"]
    fetch(vault, {"campaign": CAMPAIGN}, partial, error="provider")
