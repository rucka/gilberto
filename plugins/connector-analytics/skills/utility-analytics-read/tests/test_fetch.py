import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SOURCES = Path("anatomy/playbooks/intelligence/sources")
STATE = SOURCES / "kpis/_state.json"
SECRETS = Path(".config/gilberto/secrets/analytics")
WEEK1 = "https://eu.posthog.com/project/42/insights/123?date_from=2026-03-23&date_to=2026-03-29"
WEEK2 = WEEK1.replace("03-23", "03-30").replace("03-29", "04-05")
QUERY = {"kind": "InsightVizNode", "source": {"kind": "TrendsQuery", "series": [{"kind": "EventsNode", "event": "order"}]}}


def report(first="2026-03-23", last="2026-03-29", value=12.5, **changes):
    return {
        "id": 123, "short_id": "AbC123xy", "timezone": "UTC", "query": QUERY, "result": [{"label": "order", "aggregated_value": value}],
        "resolved_date_range": {"date_from": f"{first}T00:00:00Z", "date_to": f"{last}T23:59:59.999999Z"}, **changes,
    }


# Intercept HTTPS in the installed reader subprocess. Record no headers or queries.
STUB = """import http.client, json, os
from pathlib import Path

replies = iter(json.loads(os.environ["REPLIES"]))

class Connection:
    def __init__(self, host, timeout):
        self.host = host
    def request(self, method, path, headers):
        with (Path.home() / "calls").open("a") as log:
            print(method, self.host, path.split("?")[0], file=log)
        assert headers["Authorization"] == "Bearer synthetic-" + os.environ["EXPECTED"]
    def getresponse(self):
        self.data = next(replies)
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
    (root / "anatomy/plugins.md").write_text("| connector-analytics | enabled |\n")
    profiles = root / "anatomy/integrations/analytics"
    profiles.mkdir(parents=True)
    (tmp_path / SECRETS).mkdir(parents=True)
    for profile in ("work", "home"):
        (profiles / f"{profile}.md").write_text(
            f"---\nprovider: analytics\nprofile: {profile}\naccounts: [https://eu.posthog.com/project/42]\n"
            f"secret: keychain:gilberto/analytics/{profile}\nfallback: none\n---\n"
        )
        key = tmp_path / SECRETS / f"{profile}.env"
        key.write_text(f'GILBERTO_SECRET="synthetic-{profile}"\n')
        key.chmod(0o600)

    # Separate installs force discovery via the registry and GILBERTO_CORE_SKILLS.
    ignore = shutil.ignore_patterns("tests", "__pycache__")
    for skill in ("_lib", "gilberto-capability-fetch"):
        shutil.copytree(PLUGINS / "gilberto-core/skills" / skill, tmp_path / "core/skills" / skill, ignore=ignore)
    plugin = tmp_path / "analytics"
    shutil.copytree(PLUGINS / "connector-analytics", plugin, ignore=ignore)
    registry = tmp_path / ".claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"connector-analytics@gilberto": [{"installPath": str(plugin)}]}}))
    (tmp_path / "sitecustomize.py").write_text(STUB)
    return root


def captures(vault):
    paths = [vault / STATE, *(vault / "_ingest").glob("*")]
    return {p: p.read_bytes() for p in paths if p.exists()}


def fetch(vault, *replies, url=WEEK1, profile="work", error=None, requests=None, entry=None):
    home = vault.parent
    (vault / SOURCES / "kpis.md").write_text(
        entry or f'```yaml\n"{url}":\n  provider: analytics\n  target: intelligence/kpis\n  profile: {profile}\n```\n'
    )
    calls = home / "calls"
    calls.write_text("")
    env = dict(HOME=str(home), PATH=str(home), PYTHONPATH=str(home), GILBERTO_ROOT=str(vault),
               GILBERTO_UNATTENDED="1", REPLIES=json.dumps(replies), EXPECTED=profile)
    before = captures(vault)
    result = subprocess.run(
        [sys.executable, home / "core/skills/gilberto-capability-fetch/script.py", "--pillar=intelligence", "--source=kpis"],
        env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=30,
    )
    after = captures(vault)
    for private in ("synthetic-", "Bearer"):
        assert private not in result.stdout + result.stderr + calls.read_text()
        assert all(private.encode() not in data for data in after.values())
    lines = calls.read_text().splitlines()
    assert set(lines) <= {"GET eu.posthog.com /api/projects/42/insights/123/"}
    assert len(lines) == (len(replies) if requests is None else requests)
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


def test_two_weeks_repeat_and_profile_isolation(vault):
    first, = fetch(vault, report())["written"]
    note = vault / first
    text = note.read_text()
    assert 'source_profile: "analytics:work"' in text and "Week: 2026-03-23 to 2026-03-29 (inclusive)" in text
    assert "- order: 12.5\n" in text and "<https://eu.posthog.com/project/42/insights/AbC123xy>" in text
    before = captures(vault)

    replay = fetch(vault, report(value=99))
    assert not replay["written"] and replay["skipped"] == [{"path": first, "reason": "already-fetched"}]
    assert captures(vault) == before

    second, = fetch(vault, report("2026-03-30", "2026-04-05", 7), url=WEEK2)["written"]
    assert second != first and "- order: 7\n" in (vault / second).read_text()
    assert note.read_bytes() == before[note]
    fetch(vault, report("2026-03-30", "2026-04-05", 7), url=WEEK2)

    third, = fetch(vault, report(), profile="home")["written"]
    assert 'source_profile: "analytics:home"' in (vault / third).read_text()
    assert len({first, second, third}) == 3


def test_documented_example_runs_through_fetch(vault):
    doc = (PLUGINS / "connector-analytics/skills/utility-analytics-read/SKILL.md").read_text()
    block = re.search(r"````markdown\n(```yaml\n.*?\n```)\n````", doc, re.S).group(1)
    written = fetch(vault, report(), entry=block + "\n")["written"]
    assert len(written) == 1


def test_empty_and_failed_reads_leave_state_then_recover(vault):
    empty = fetch(vault, report(result=[]))
    assert not empty["written"] and not empty["skipped"] and not captures(vault)
    fetch(vault, 401, error="auth")
    fetch(vault, 404, error="not-found")
    fetch(vault, 429, 429, 429, error="rate-limit")
    fetch(vault, report("2026-03-24", "2026-03-30"), error="provider")
    fetch(vault, report(result=[{"label": "order"}]), error="provider")
    path, = fetch(vault, 429, report())["written"]
    assert (vault / path).exists()


def test_before_network_access(vault):
    fetch(vault, url=WEEK1.replace("03-29", "03-28"), error="provider")
    fetch(vault, url=WEEK1.replace("03-29", "03-22"), error="provider")
    fetch(vault, url=WEEK1.replace("eu.", "evil."), error="provider")
    fetch(vault, profile="missing", error="profile-unresolved")
    (vault.parent / SECRETS / "work.env").unlink()
    fetch(vault, error="auth")
