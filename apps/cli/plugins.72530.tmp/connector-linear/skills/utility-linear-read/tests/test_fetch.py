import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SOURCES = Path("anatomy/playbooks/projects/sources")
STATE = SOURCES / "linear/_state.json"
WORKSPACE = "00000000-0000-4000-8000-000000000001"
PROJECT = "00000000-0000-4000-8000-000000000002"
OTHER = "00000000-0000-4000-8000-000000000003"
URL = "https://linear.app/acme/project/status-abcdef012345"
ACCESS = {"data": {"organization": {"id": WORKSPACE}, "project": {"id": PROJECT, "url": URL}}}

# Fetch launches the installed reader in a child interpreter. Replace only HTTPS.
STUB = """import http.client, json, os
from pathlib import Path

replies = iter(json.loads(os.environ["REPLIES"]))

class Connection:
    status = 200
    def __init__(self, host, timeout):
        assert host == "api.linear.app"
    def request(self, method, path, body, headers):
        with (Path.home() / "calls").open("a") as log:
            print(body, file=log)
        assert (method, path) == ("POST", "/graphql")
        assert headers["Authorization"] == "synthetic-work"
    def getresponse(self):
        return self
    def read(self):
        return json.dumps(next(replies)).encode()
    def close(self):
        pass

http.client.HTTPSConnection = Connection
"""


def issue(number, state="Open", day=1, project=PROJECT):
    return {
        "id": f"10000000-0000-4000-8000-{number:012d}", "project": {"id": project},
        "title": f"Task {number}", "state": {"name": state},
        "url": f"https://linear.app/acme/issue/ACM-{number}/task-{number}",
        "updatedAt": f"2026-12-{day:02d}T10:00:00.000Z",
    }


def page(nodes, cursor=None):
    info = {"hasNextPage": cursor is not None, "endCursor": cursor}
    return {"data": {"project": {"id": PROJECT, "issues": {"nodes": nodes, "pageInfo": info}}}}


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / SOURCES).mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-linear | enabled |\n")
    (root / SOURCES / "linear.md").write_text(
        f"```yaml\n{URL}:\n  provider: linear\n  profile: work\n```\n"
    )
    (root / "anatomy/preferences.md").write_text("## Integrations\nlinear: home\n")
    profiles = root / "anatomy/integrations/linear"
    profiles.mkdir(parents=True)
    secrets = tmp_path / ".config/gilberto/secrets/linear"
    secrets.mkdir(parents=True)
    for name, workspace in (("work", WORKSPACE), ("home", OTHER)):
        (profiles / f"{name}.md").write_text(
            f"---\nprovider: linear\nprofile: {name}\nsecret: keychain:gilberto/linear/{name}\n"
            f"accounts: [workspace:{workspace}]\nchannels: [project:{PROJECT}]\n---\n"
        )
        key = secrets / f"{name}.env"
        key.write_text(f'GILBERTO_SECRET="synthetic-{name}"\n')
        key.chmod(0o600)

    # Separate installs prevent discovery through sibling checkout paths.
    ignore = shutil.ignore_patterns("tests", "__pycache__")
    for skill in ("_lib", "gilberto-capability-fetch"):
        shutil.copytree(PLUGINS / "gilberto-core/skills" / skill, tmp_path / "core/skills" / skill, ignore=ignore)
    plugin = tmp_path / "linear"
    shutil.copytree(PLUGINS / "connector-linear", plugin, ignore=ignore)
    registry = tmp_path / ".claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"connector-linear@gilberto": [{"installPath": str(plugin)}]}}))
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
        [sys.executable, home / "core/skills/gilberto-capability-fetch/script.py", "--source=linear"],
        env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
    )
    assert "synthetic-" not in result.stdout + result.stderr + calls.read_text()
    assert all(b"synthetic-" not in data for data, _ in snapshot(vault).values())
    requests = [json.loads(line) for line in calls.read_text().splitlines()]
    assert len(requests) == len(replies)
    for i, request in enumerate(requests):
        assert request["query"].strip().startswith("query ") and not re.search(r"\bmutation\b", request["query"])
        assert ("issues" in request["query"]) == (i > 0)
        expected = {"id": PROJECT}
        if i:
            expected["after"] = "next" if i > 1 else None
        assert request["variables"] == expected
    assert result.returncode == int(bool(error)), (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    if error:
        assert not out["written"] and not out["skipped"]
        failure, = out["errors"]
        assert failure["code"] == "UTILITY_ERROR" and failure["utility_code"] == error
    else:
        assert not out["errors"]
    return out


def test_paginated_capture_replay_and_return_to_original_state(vault):
    first = page([issue(1), issue(3, project=OTHER)], "next")
    last = page([issue(1), issue(2)])
    paths = fetch(vault, ACCESS, first, last)["written"]
    assert len(paths) == 2 and set((vault / "_ingest").iterdir()) == {vault / p for p in paths}
    for number, path in enumerate(paths, 1):
        text = (vault / path).read_text()
        assert 'source_profile: "linear:work"' in text and f'<{issue(number)["url"]}>' in text
        assert f"# Task {number}" in text and "State: Open" in text
    before = snapshot(vault)
    replay = fetch(vault, ACCESS, first, last)
    assert not replay["written"]
    assert replay["skipped"] == [{"path": p, "reason": "already-fetched"} for p in paths]
    assert snapshot(vault) == before

    ids = json.loads((vault / STATE).read_text())[URL]["fetched"]
    assert len(set(ids)) == len(ids) == 2
    for day, state in ((2, "Done"), (3, "Open")):
        changed = issue(1, state, day)
        out = fetch(vault, ACCESS, page([changed, issue(2)]))
        path, = out["written"]
        assert path not in paths and f"State: {state}" in (vault / path).read_text()
        assert out["skipped"] == [{"path": paths[1], "reason": "already-fetched"}]
        paths.append(path)
        assert set((vault / "_ingest").iterdir()) == {vault / p for p in paths}
        ids.append(f"linear:work:{PROJECT}:{changed['id']}:{changed['updatedAt']}")
        assert json.loads((vault / STATE).read_text()) == {URL: {"fetched": ids}}


@pytest.mark.parametrize("newest_first", [True, False])
def test_overlapping_pages_capture_newest_revision_once(vault, newest_first):
    old = dict(issue(1), updatedAt="2026-12-01T10:00:00Z")
    new = dict(issue(1, "Done"), updatedAt="2026-12-01T10:00:00.001Z")
    original, = fetch(vault, ACCESS, page([old]))["written"]

    first, last = (new, old) if newest_first else (old, new)
    pages = page([first], "next"), page([last])
    capture = fetch(vault, ACCESS, *pages)
    path, = capture["written"]
    assert not capture["skipped"] and path != original
    assert "State: Done" in (vault / path).read_text()

    before = snapshot(vault)
    replay = fetch(vault, ACCESS, *pages)
    assert not replay["written"]
    assert replay["skipped"] == [{"path": path, "reason": "already-fetched"}]
    assert snapshot(vault) == before


def test_empty_project_then_missing_key_without_account_fallback(vault):
    before = snapshot(vault)
    out = fetch(vault, ACCESS, page([]))
    assert not out["written"] and not out["skipped"] and snapshot(vault) == before
    (vault.parent / ".config/gilberto/secrets/linear/work.env").unlink()
    fetch(vault, error="auth")
    assert snapshot(vault) == before


@pytest.mark.parametrize("replies,code", [
    (({"data": {**ACCESS["data"], "organization": {"id": OTHER}}},), "auth"),
    (({"errors": [{"message": "synthetic-work", "extensions": {"code": "FORBIDDEN"}}]},), "auth"),
    ((ACCESS, page([issue(2)], "next"), {**page([issue(3)]), "errors": [{"message": "synthetic-work"}]}), "provider"),
])
def test_failed_capture_preserves_notes_and_state(vault, replies, code):
    fetch(vault, ACCESS, page([issue(1)]))
    before = snapshot(vault)
    fetch(vault, *replies, error=code)
    assert snapshot(vault) == before
