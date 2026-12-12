import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SOURCES = Path("anatomy/playbooks/projects/sources")
STATE = SOURCES / "github/_state.json"
ISSUE = "https://github.com/team/project/issues/42"
PR = "https://github.com/team/project/pull/42"
ITEM = {"number": 42, "title": "Brief", "body": "Notes", "state": "open"}


@pytest.fixture
def fetch(tmp_path):
    root = tmp_path / "vault"
    (root / SOURCES).mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-github | 1 | today | yes |\n")
    integration = root / "anatomy/integrations/github/default.md"
    integration.parent.mkdir(parents=True)
    integration.write_text("---\ntype: integration\nprovider: github\nprofile: default\nfallback: none\n---\n")

    # Separate installs leave no sibling-checkout fallback for either script.
    core = tmp_path / "core/skills"
    ignore = shutil.ignore_patterns("tests", "__pycache__")
    for skill in ("_lib", "gilberto-capability-fetch"):
        shutil.copytree(PLUGINS / "gilberto-core/skills" / skill, core / skill, ignore=ignore)
    plugin = tmp_path / "github"
    shutil.copytree(PLUGINS / "connector-github", plugin, ignore=ignore)
    registry = tmp_path / ".claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"connector-github@gilberto": [{"installPath": str(plugin)}]}}))

    gh = tmp_path / "gh"
    gh.write_text("""#!/bin/sh
echo "$*" >> "$HOME/calls"
if [ "$1" = auth ]; then
    echo "private account details" >&2
    exit "$AUTH_STATUS"
fi
if [ "$REPLY_JSON" = null ]; then
    echo "gh: private (HTTP 403)" >&2
    exit 1
fi
printf '%s' "$REPLY_JSON"
""")
    gh.chmod(0o700)

    def run(url=ISSUE, item=ITEM, profile="default", *, signed_in=True, error=None):
        explicit = f"  profile: {profile}\n" if profile else ""
        (root / SOURCES / "github.md").write_text(
            f"```yaml\n{url}:\n  provider: github\n  target: projects/brief\n{explicit}```\n"
        )
        calls = tmp_path / "calls"
        calls.write_text("")
        env = dict(HOME=str(tmp_path), PATH=str(tmp_path), GILBERTO_ROOT=str(root),
                   GILBERTO_UNATTENDED="1", REPLY_JSON=json.dumps(item), AUTH_STATUS=str(int(not signed_in)))
        p = subprocess.run(
            [sys.executable, core / "gilberto-capability-fetch/script.py", "--pillar=projects", "--source=github"],
            env=env, text=True, capture_output=True, timeout=15, stdin=subprocess.DEVNULL,
        )
        assert p.returncode == int(bool(error)), (p.stdout, p.stderr)
        assert "private" not in p.stdout + p.stderr
        out = json.loads(p.stdout)
        if error:
            assert not out["written"] and not out["skipped"]
            problem, = out["errors"]
            assert problem.get("utility_code", problem["code"]) == error
        if error in ("PROFILE_UNRESOLVED", "profile-unresolved", "provider"):
            assert not calls.read_text()
        else:
            expected = ["auth status --active --hostname github.com --no-refresh"]
            if signed_in:
                path = url.removeprefix("https://github.com/").replace("/pull/", "/pulls/")
                expected.append(f"api --hostname github.com --method GET repos/{path}")
            assert calls.read_text().splitlines() == expected
        return out

    return run


def captures(root):
    paths = [root / STATE, *(root / "_ingest").glob("*")]
    return {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino) for p in paths if p.exists()}


def test_missing_login_blocks_even_a_public_issue(tmp_path, fetch):
    fetch(signed_in=False, error="auth")
    assert not captures(tmp_path / "vault")


@pytest.mark.parametrize("url,initial,change,state", [
    (ISSUE, ITEM, dict(ITEM, state="closed"), "closed"),
    (PR, dict(ITEM, merged=False), dict(ITEM, state="closed", merged=True), "merged"),
])
def test_capture_replay_transition_and_failure(tmp_path, fetch, url, initial, change, state):
    root = tmp_path / "vault"
    first, = fetch(url, initial)["written"]
    note = root / first
    assert note.parent == root / "_ingest"
    assert f"]({url})" in note.read_text() and 'state: "open"' in note.read_text()
    before = captures(root)
    assert set(before) == {note, root / STATE}
    original_id, = json.loads((root / STATE).read_text())[url]["fetched"]

    replay = fetch(url, initial)
    assert not replay["written"] and replay["skipped"] == [{"path": first, "reason": "already-fetched"}]
    assert captures(root) == before

    second, = fetch(url, change)["written"]
    after = captures(root)
    assert set(after) - set(before) == {root / second}
    assert after[note] == before[note] and f'state: "{state}"' in (root / second).read_text()
    old, new = json.loads((root / STATE).read_text())[url]["fetched"]
    assert old == original_id and new != old

    fetch(url, None, error="auth")
    assert captures(root) == after
    fetch(url + "/comments", error="provider")
    assert captures(root) == after


def test_same_number_in_different_repositories(tmp_path, fetch):
    root = tmp_path / "vault"
    other = ISSUE.replace("/project/", "/other/")
    first, = fetch()["written"]
    second, = fetch(other)["written"]
    assert first != second and (root / first).exists() and (root / second).exists()
    state = json.loads((root / STATE).read_text())
    assert state[ISSUE]["fetched"] != state[other]["fetched"]


@pytest.mark.parametrize("explicit,nearest,parent,global_profile,error", [
    ("default", "work", "work", "work", None),
    (None, "default", "work", "work", None),
    (None, None, "default", "work", None),
    (None, None, None, "default", None),
    (None, None, None, None, "PROFILE_UNRESOLVED"),
    ("work", "default", None, "default", "profile-unresolved"),
    (None, "work", "default", "default", "profile-unresolved"),
])
def test_profile_precedence(tmp_path, fetch, explicit, nearest, parent, global_profile, error):
    root = tmp_path / "vault"
    target = root / "projects/brief"
    target.mkdir(parents=True)
    for folder, binding in ((target, nearest), (target.parent, parent)):
        if binding:
            (folder / f"{folder.name}.md").write_text(f"---\nconnectors: {{github: {binding}}}\n---\n")
    if global_profile:
        (root / "anatomy/preferences.md").write_text(f"## Integrations\ngithub: {global_profile}\n")
    out = fetch(profile=explicit, error=error)
    if error:
        assert not captures(root)
    else:
        note, = out["written"]
        assert 'source_profile: "github:default"' in (root / note).read_text()


@pytest.mark.parametrize("url", [
    ISSUE + "?token=private", ISSUE + "#private", ISSUE.replace("github.com", "private@github.com"),
])
def test_rejected_link_does_not_leak_credentials(tmp_path, fetch, url):
    fetch(url, error="provider")
    assert not captures(tmp_path / "vault")
