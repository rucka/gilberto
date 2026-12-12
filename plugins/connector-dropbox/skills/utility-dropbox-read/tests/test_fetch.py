import hashlib
import json
import os
import runpy
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[3]
CORE = PLUGIN.parent / "gilberto-core/skills"
ALIAS = "dropbox:///brief"
LINK = "https://www.dropbox.com/scl/fi/private-{}/Brief.md?rlkey=private-key"
SOURCES = Path("anatomy/playbooks/work/sources")
STATE = SOURCES / "dropbox/_state.json"
TEXT = "---\ntype: forged\ncreated: forged\n---\nRésumé ☕"

# Loaded by the installed reader in its own interpreter. Only HTTPS is simulated.
STUB = """import http.client, json, os
from pathlib import Path

home = Path.home()
replies = iter(json.loads(os.environ["REPLIES"]))

class Connection:
    def __init__(self, host, timeout):
        assert host == "content.dropboxapi.com"
    def request(self, method, path, headers):
        assert (method, path) == ("POST", "/2/sharing/get_shared_link_file")
        profile = os.environ["EXPECTED"]
        assert headers["Authorization"] == f"Bearer private-token-{profile}"
        link = f"https://www.dropbox.com/scl/fi/private-{profile}/Brief.md?rlkey=private-key"
        assert json.loads(headers["Dropbox-API-Arg"]) == {"url": link}
        with (home / "requests").open("a") as log:
            print("read", file=log)
    def getresponse(self):
        reply = next(replies)
        if reply == "timeout":
            raise TimeoutError("private-timeout")
        self.data = (home / "document").read_bytes()
        self.length = len(self.data) + (reply == "truncated")
        self.status = reply if isinstance(reply, int) else 200
        if reply in ("shared_link_access_denied", "shared_link_not_found"):
            self.status = 409
            self.data = json.dumps({"error": {".tag": reply}, "error_summary": "private-detail"}).encode()
        return self
    def getheader(self, name):
        assert name == "Dropbox-API-Result"
        return json.dumps({".tag": "file", "name": os.environ["NAME"], "size": self.length})
    def read(self, size):
        return self.data[:size]
    def close(self):
        pass

http.client.HTTPSConnection = Connection
"""


@pytest.fixture
def vault(tmp_path, monkeypatch):
    root = tmp_path / "vault"
    (root / SOURCES).mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-dropbox | enabled |\n")
    plugins = tmp_path / ".claude/plugins"
    installed = shutil.copytree(PLUGIN, plugins / "installed")
    registry = {"connector-dropbox@gilberto": [{"installPath": str(installed)}]}
    (plugins / "installed_plugins.json").write_text(json.dumps({"plugins": registry}))
    (tmp_path / "sitecustomize.py").write_text(STUB)
    home = str(tmp_path)
    # Empty executable search path disables keychain tools.
    monkeypatch.setattr(os, "environ", {"HOME": home, "PATH": home, "PYTHONPATH": home,
                                       "GILBERTO_ROOT": str(root), "GILBERTO_UNATTENDED": "1"})
    monkeypatch.syspath_prepend(str(CORE))
    from _lib import secrets

    for profile in ("work", "nearest", "outer", "global"):
        value = {"token": f"private-token-{profile}", "links": {"brief": LINK.format(profile)}}
        secrets.set("dropbox", profile, json.dumps(value))
    return root


def snapshot(vault):
    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in vault.rglob("*") if p.is_file()}


@pytest.fixture
def fetch(vault, monkeypatch, capsys):
    main = runpy.run_path(str(CORE / "gilberto-capability-fetch/script.py"))["main"]
    home = vault.parent
    run = subprocess.run
    calls = []

    def observe(*args, **kwargs):
        result = run(*args, **kwargs)
        calls.append(result)
        return result

    monkeypatch.setattr(subprocess, "run", observe)

    def capture(text=TEXT, name="Brief.md", profile="work", explicit=True, replies=(200,), error=None):
        fields = f"  profile: {profile}" if explicit else ""
        source = f'"{ALIAS}":\n  provider: dropbox\n  target: work/project\n{fields}'
        path = vault / SOURCES / "dropbox.md"
        config = f"```yaml\n{source}\n```\n"
        if not path.exists() or path.read_text() != config:
            path.write_text(config)
        (home / "document").write_bytes(text.encode())
        (home / "requests").write_text("")
        os.environ.update(NAME=name, REPLIES=json.dumps(replies), EXPECTED=profile or "")
        before = snapshot(vault)
        calls.clear()
        status = main(["--source=dropbox"])
        stdout, stderr = capsys.readouterr()
        out = json.loads(stdout)
        assert status == (1 if error else 0), out
        if profile is None:
            assert not calls
        else:
            reader, = calls
            assert Path(reader.args[1]) == home / ".claude/plugins/installed/skills/utility-dropbox-read/script.py"
            assert reader.args[2:] == [f"--url={ALIAS}", f"--profile={profile}"]
            assert "private-" not in reader.stdout + reader.stderr
        assert (home / "requests").read_text().splitlines() == ["read"] * len(replies)
        after = snapshot(vault)
        assert "private-" not in stdout + stderr
        assert all("private-" not in str(path) and b"private-" not in data for path, (_, data) in after.items())
        if error:
            assert not out["written"] and not out["skipped"] and before == after
            failure, = out["errors"]
            if profile is None:
                assert failure["code"] == "PROFILE_UNRESOLVED"
            else:
                assert failure["code"] == "UTILITY_ERROR" and failure["utility_code"] == error
        return out

    return capture


def test_capture_repeat_edit_and_revert(vault, fetch):
    from _lib import frontmatter

    first, = fetch()["written"]
    fm, body = frontmatter.parse((vault / first).read_text())
    assert fm == {"type": "intelligence-source", "source": ALIAS, "source_profile": "dropbox:work",
                  "created": date.today().isoformat()}
    assert body == TEXT

    def expect_original_skipped(*revisions):
        ids = ["dropbox:work:" + hashlib.sha256(text.encode()).hexdigest() for text in revisions]
        assert json.loads((vault / STATE).read_text()) == {ALIAS: {"fetched": ids}}
        before = snapshot(vault)
        retry = fetch()
        assert not retry["written"] and retry["skipped"] == [{"path": first, "reason": "already-fetched"}]
        assert snapshot(vault) == before

    assert list((vault / "_ingest").iterdir()) == [vault / first]
    expect_original_skipped(TEXT)
    edited = "x" * (1024 * 1024)
    second, = fetch(edited, "Notes.txt")["written"]
    assert frontmatter.parse((vault / second).read_text())[1] == edited
    assert set((vault / "_ingest").iterdir()) == {vault / first, vault / second}
    assert frontmatter.parse((vault / first).read_text()) == (fm, body)
    expect_original_skipped(TEXT, edited)


def test_same_content_across_profiles(vault, fetch):
    (vault / "anatomy/preferences.md").write_text("## Integrations\n\ndropbox: global\n")
    (vault / "work/project").mkdir(parents=True)
    (vault / "work/work.md").write_text("---\nconnectors: {dropbox: outer}\n---\n")
    binding = vault / "work/project/project.md"
    binding.write_text("---\nconnectors: {dropbox: nearest}\n---\n")
    for profile in ("work", "nearest", "global"):
        if profile == "global":
            binding.unlink()
            (vault / "work/work.md").unlink()
        rel, = fetch(profile=profile, explicit=profile == "work")["written"]
        assert f'source_profile: "dropbox:{profile}"' in (vault / rel).read_text()
    assert len(set(json.loads((vault / STATE).read_text())[ALIAS]["fetched"])) == 3
    assert len(list((vault / "_ingest").iterdir())) == 3


def test_unresolved_before_network(fetch):
    fetch(profile=None, explicit=False, replies=(), error="PROFILE_UNRESOLVED")


@pytest.mark.parametrize("replies, code", [
    ((), "auth"), ((403,), "auth"), (("shared_link_access_denied",), "auth"),
    (("shared_link_not_found",), "not-found"), ((429,) * 3, "rate-limit"),
    (("timeout",) * 3, "provider"), (("truncated",) * 3, "provider"),
])
def test_failure_preserves_capture_without_fallback(vault, fetch, replies, code):
    (vault / "anatomy/preferences.md").write_text("## Integrations\n\ndropbox: global\n")
    fetch()
    if not replies:
        (vault.parent / ".config/gilberto/secrets/dropbox/work.env").unlink()
    fetch("new revision", replies=replies, error=code)


def test_transient_recovery(fetch):
    assert len(fetch(replies=(429, "timeout", 200))["written"]) == 1
