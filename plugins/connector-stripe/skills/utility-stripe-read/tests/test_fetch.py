import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
FETCH = PLUGINS / "gilberto-core/skills/gilberto-capability-fetch"
SOURCES = Path("anatomy/playbooks/projects/sources")
STATE = SOURCES / "stripe/_state.json"
URL = "https://api.stripe.com/v1/balance_transactions"
START = int(datetime.fromisoformat("2025-12-29T00:00:00Z").timestamp())
WEEK = 7 * 86400
CHARGE = {
    "object": "balance_transaction", "id": "txn_A", "net": 9700, "currency": "usd",
    "created": START, "reporting_category": "charge", "description": "private customer",
}

# Fetch launches the reader in another interpreter. Freeze UTC and intercept HTTPS there.
STUB = """import datetime, http.client, json, os, time
from pathlib import Path

class Clock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(int(os.environ["NOW"]), tz)

class Connection:
    def __init__(self, host, timeout):
        self.host = host
    def request(self, method, path, body=None, headers=None):
        authorized = headers == {"Authorization": "Bearer rk_test_" + os.environ["ACCOUNT"]}
        with (Path.home() / "calls").open("a") as log:
            print(json.dumps([method, self.host, path, body, authorized]), file=log)
    def getresponse(self):
        self.status, self.data = next(replies)
        return self
    def getheader(self, name, default=None):
        return default
    def read(self):
        return json.dumps(self.data).encode()
    def close(self):
        pass

replies = iter(json.loads(os.environ["REPLIES"]))
http.client.HTTPSConnection = Connection
datetime.datetime = Clock
time.sleep = lambda seconds: None
"""


def page(*rows, more=False):
    return 200, {"object": "list", "url": "/v1/balance_transactions", "data": rows, "has_more": more}


def source(vault, profile="work", url=URL):
    explicit = f"  profile: {profile}\n" if profile else ""
    (vault / SOURCES / "stripe.md").write_text(
        f"```yaml\n{url}:\n  provider: stripe\n{explicit}```\n"
    )


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / SOURCES).mkdir(parents=True)
    source(root)
    (root / "anatomy/plugins.md").write_text("| connector-stripe | enabled |\n")
    (root / "anatomy/preferences.md").write_text("## Integrations\nstripe: work\n")
    (root / "projects").mkdir()
    (root / "projects/projects.md").write_text("---\nconnectors: {stripe: home}\n---\n")
    profiles = root / "anatomy/integrations/stripe"
    profiles.mkdir(parents=True)
    secrets = tmp_path / ".config/gilberto/secrets/stripe"
    secrets.mkdir(parents=True)
    for name in ("work", "home"):
        (profiles / f"{name}.md").write_text(
            f"---\nprovider: stripe\nprofile: {name}\nsecret: keychain:gilberto/stripe/{name}\n---\n"
        )
        key = secrets / f"{name}.env"
        key.write_text(f'GILBERTO_SECRET="rk_test_{name}"\n')
        key.chmod(0o600)
    # Separate installs force Fetch to locate Stripe through the plugin registry.
    ignore = shutil.ignore_patterns("tests", "__pycache__")
    for skill in ("_lib", FETCH.name):
        shutil.copytree(FETCH.parent / skill, tmp_path / "core/skills" / skill, ignore=ignore)
    plugin = tmp_path / "stripe"
    shutil.copytree(PLUGINS / "connector-stripe", plugin, ignore=ignore)
    registry = tmp_path / ".claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"connector-stripe@gilberto": [{"installPath": str(plugin)}]}}))
    (tmp_path / "sitecustomize.py").write_text(STUB)
    return root


def snapshot(vault):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in vault.rglob("*") if p.is_file()}


def fetch(vault, *replies, account="work", now=START + WEEK, error=None):
    home = vault.parent
    calls = home / "calls"
    calls.write_text("")
    env = {"HOME": str(home), "PATH": str(home), "PYTHONPATH": str(home), "GILBERTO_ROOT": str(vault),
           "GILBERTO_UNATTENDED": "1", "REPLIES": json.dumps(replies), "ACCOUNT": account, "NOW": str(now)}
    before = snapshot(vault)
    result = subprocess.run(
        [sys.executable, home / "core/skills" / FETCH.name / "script.py", "--pillar=projects", "--source=stripe"],
        env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
    )
    after = snapshot(vault)
    assert "sensitive-value" not in result.stdout + result.stderr
    for private in ("rk_test_", "private customer", "txn_"):
        assert private not in result.stdout + result.stderr
        assert all(private.encode() not in data for data, _ in after.values())
    requests = calls.read_text().splitlines()
    assert len(requests) == len(replies)
    for request in requests:
        method, host, path, body, authorized = json.loads(request)
        assert (method, host, body, authorized) == ("GET", "api.stripe.com", None, True)
        assert path.startswith("/v1/balance_transactions?") and "rk_test_" not in path
    assert result.returncode == int(bool(error)), (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    if error:
        assert out["status"] == "error" and not out["written"] and not out["skipped"]
        failure, = out["errors"]
        if error == "PROFILE_UNRESOLVED":
            assert failure["code"] == error
        else:
            assert failure["code"] == "UTILITY_ERROR" and failure["utility_code"] == error
        assert before == after
    else:
        assert not out["errors"]
    return out


def test_first_snapshot_survives_replay_and_other_profiles_and_weeks(vault):
    refund = dict(CHARGE, id="txn_B", net=-2000, reporting_category="refund")
    yen = dict(CHARGE, id="txn_C", net=500, currency="jpy")
    first, = fetch(vault, page(CHARGE, refund, more=True), page(refund, yen))["written"]
    text = (vault / first).read_text()
    assert 'source_profile: "stripe:work"' in text and URL in text
    assert "Stripe" in text and "Net payment proceeds" in text
    assert "2025-12-29T00:00:00Z" in text and "2026-01-05T00:00:00Z" in text
    assert "- USD +77.00" in text.splitlines() and "- JPY +500" in text.splitlines()
    before = snapshot(vault)
    replay = fetch(vault, page(dict(CHARGE, net=1)))
    assert replay["skipped"] == [{"path": first, "reason": "already-fetched"}]
    assert not replay["written"] and before == snapshot(vault)

    source(vault, profile=None)
    second, = fetch(vault, page(), account="home")["written"]
    assert 'source_profile: "stripe:home"' in (vault / second).read_text()
    assert "No matching transactions" in (vault / second).read_text()
    (vault / "projects/projects.md").unlink()
    third, = fetch(vault, page(), now=START + 2 * WEEK)["written"]
    assert 'source_profile: "stripe:work"' in (vault / third).read_text()
    assert "2026-01-12T00:00:00Z" in (vault / third).read_text()
    assert set((vault / "_ingest").iterdir()) == {vault / p for p in (first, second, third)}
    assert snapshot(vault)[vault / first] == before[vault / first]
    ids = json.loads((vault / STATE).read_text())[URL]["fetched"]
    assert len(set(ids)) == len(ids) == 3


def test_profile_or_secret_missing_never_falls_back(vault):
    (vault.parent / ".config/gilberto/secrets/stripe/work.env").unlink()
    fetch(vault, error="auth")
    source(vault, profile="missing")
    fetch(vault, error="profile-unresolved")
    source(vault, profile=None)
    (vault / "projects/projects.md").unlink()
    (vault / "anatomy/preferences.md").unlink()
    fetch(vault, error="PROFILE_UNRESOLVED")


def test_hostile_source_never_contacted_or_echoed(vault):
    source(vault, url="https://invalid.example/?key=sensitive-value")
    failure, = fetch(vault, error="provider")["errors"]
    assert failure["url"] == "[redacted]"


@pytest.mark.parametrize("late,code", [
    ([(403, {"error": "rk_test_work"})], "auth"),
    ([(404, {})], "not-found"),
    ([(429, {})] * 3, "rate-limit"),
    ([(503, {})] * 3, "provider"),
    ([page(dict(CHARGE, net=None))], "provider"),
    pytest.param([page()], "provider", id="empty-promised-page"),
])
def test_failed_second_page_preserves_existing_digest_and_state(vault, late, code):
    source(vault, profile="home")
    fetch(vault, page(), account="home")
    source(vault)
    fetch(vault, page(CHARGE, more=True), *late, error=code)


def test_fetch_guides_recovery_by_code():
    guide = (FETCH / "SKILL.md").read_text()
    assert "utility_code" in guide
    for code, action in (
        ("PROFILE_UNRESOLVED", "configure|choose|set|select|specify|check"),
        ("profile-unresolved", "configure|choose|set|select|specify|check"),
        ("auth", "key|permission|access"), ("not-found", "account|access|source"),
        ("rate-limit", "wait|later|backoff"), ("provider", "retry|check|inspect"),
    ):
        assert re.search(rf"`{code}`.*\b({action})\b", guide, re.I), code
