import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[4]
SITE = "sc-domain:example.org"
WEEK = f"{SITE}|2025-03-06|2025-03-12"
SOURCES = "anatomy/playbooks/intelligence/sources"

# Fetch starts the installed utility in a new interpreter. Replace only HTTPS.
GOOGLE = """import http.client, json, os
from pathlib import Path
from urllib.parse import parse_qs, quote

class Google:
    def __init__(self, host, timeout):
        self.host = host
        self.status = 200

    def request(self, method, url, body=None, headers=None):
        assert method == "POST"
        site, start, end = os.environ["SOURCE"].split("|")
        if self.host == "oauth2.googleapis.com":
            assert url == "/token"
            form = parse_qs(body.decode() if isinstance(body, bytes) else body)
            assert form["refresh_token"] == ["private-" + os.environ["PROFILE"]]
            self.data = {"access_token": "private-access", "token_type": "Bearer"}
        else:
            assert self.host == "www.googleapis.com"
            assert url == "/webmasters/v3/sites/" + quote(site, safe="") + "/searchAnalytics/query"
            assert headers["Authorization"] == "Bearer private-access"
            assert json.loads(body) == dict(startDate=start, endDate=end, type="web",
                                            dimensions=["date"], aggregationType="byProperty", dataState="all")
            row = dict(keys=[start], clicks=0, impressions=23)
            self.data = {"rows": [row]}
            mode = os.environ["MODE"]
            if mode == "empty":
                self.data = {}
            elif mode == "incomplete":
                self.data["metadata"] = {"firstIncompleteDate": end}
            elif mode == "denied":
                self.status = 403
                self.data = {"error": {"message": "private-denial"}}
            elif mode == "malformed":
                row["clicks"] = "private-bad-count"
        with (Path.home() / "calls").open("a") as calls:
            print(self.host, file=calls)

    def getresponse(self):
        return self

    def read(self, *args):
        return json.dumps(self.data).encode()

    def close(self):
        pass

http.client.HTTPSConnection = Google

if os.environ.get("PROFILE") == "service":
    import sys, types
    if os.environ["MODE"] == "nonposix":
        del os.getuid
    for name in ("google", "google.auth", "google.auth.exceptions", "google.auth.transport",
                 "google.auth.transport.requests", "google.oauth2", "google.oauth2.service_account"):
        sys.modules[name] = types.ModuleType(name)
    class GoogleAuthError(Exception): pass
    class TransportError(GoogleAuthError): pass
    sys.modules["google.auth.exceptions"].GoogleAuthError = GoogleAuthError
    sys.modules["google.auth.exceptions"].TransportError = TransportError
    sys.modules["google.auth.transport.requests"].Request = lambda: (lambda **kwargs: None)
    class Credentials:
        @classmethod
        def from_service_account_info(cls, key, *, scopes):
            assert key["private_key"] == "private-fixture-key"
            assert scopes == ["https://www.googleapis.com/auth/webmasters.readonly"]
            return cls()
        def refresh(self, request):
            with (Path.home() / "calls").open("a") as calls:
                print("service-account", file=calls)
            if os.environ["MODE"] == "refreshDenied":
                raise GoogleAuthError("private-provider-error")
            if os.environ["MODE"] == "transport":
                raise TransportError("private-network-error")
            self.token = "private-access"
    sys.modules["google.oauth2.service_account"].Credentials = Credentials
"""


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / SOURCES).mkdir(parents=True)
    (root / "anatomy/plugins.md").write_text("| connector-search-console | 0.0.0 | 2025-01-01 | yes |  |\n")
    install = tmp_path / ".claude/plugins"
    install.mkdir(parents=True)
    reader = install / "reader"
    shutil.copytree(PLUGINS / "connector-search-console", reader)
    # Isolate core from repo plugins so only marketplace discovery can succeed.
    core = tmp_path / "core/skills"
    for folder in ("_lib", "gilberto-capability-fetch"):
        shutil.copytree(PLUGINS / "gilberto-core/skills" / folder, core / folder)
    (install / "installed_plugins.json").write_text(json.dumps({
        "plugins": {"connector-search-console@gilberto": [{"installPath": str(reader)}]}
    }))
    (tmp_path / "sitecustomize.py").write_text(GOOGLE)
    profiles = root / "anatomy/integrations/search-console"
    profiles.mkdir(parents=True)
    secrets = tmp_path / ".config/gilberto/secrets/search-console"
    secrets.mkdir(parents=True)
    for name in ("work", "team", "personal"):
        (profiles / f"{name}.md").write_text(
            f"---\nprovider: search-console\nprofile: {name}\nsecret: keychain:gilberto/search-console/{name}\n---\n"
        )
        value = dict(client_id="private-id", client_secret="private-secret", refresh_token=f"private-{name}",
                     scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
        secret = secrets / f"{name}.env"
        secret.write_text("GILBERTO_SECRET=" + json.dumps(json.dumps(value)))
        secret.chmod(0o600)
    return root


def fetch(root, source=WEEK, profile="work", mode="final", explicit=True, error=None, expected=None):
    fields = f"  profile: {profile}\n" if explicit else ""
    (root / SOURCES / "search.md").write_text(
        f'```yaml\n"{source}":\n  provider: search-console\n  target: projects/blog\n{fields}```\n'
    )
    home = str(root.parent)
    calls = root.parent / "calls"
    calls.write_text("")
    # Empty PATH prevents access to the machine's keychain.
    env = dict(HOME=home, PATH=home, PYTHONPATH=home, GILBERTO_ROOT=str(root), GILBERTO_UNATTENDED="1",
               PROFILE=profile, MODE=mode, SOURCE=source)
    script = root.parent / "core/skills/gilberto-capability-fetch/script.py"
    proc = subprocess.run([sys.executable, str(script), "--pillar=intelligence", "--source=search"],
                          env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    assert "private-" not in proc.stdout + proc.stderr
    assert all(b"private-" not in f.read_bytes() for f in root.rglob("*") if f.is_file())
    out = json.loads(proc.stdout)
    assert proc.returncode == (1 if error else 0), out
    if error:
        failure, = out["errors"]
        assert failure.get("utility_code", failure["code"]) == error
        assert failure["url"] == source
        assert not out["written"] and not out["skipped"]
    if expected is None:
        expected = [] if error == "PROFILE_UNRESOLVED" else ["oauth2.googleapis.com", "www.googleapis.com"]
    assert calls.read_text().splitlines() == expected
    return out


def snapshot(vault):
    return {p: p.read_bytes() for p in [*vault.glob("_ingest/*.md"), *vault.rglob("_state.json")]}


def test_finalization_replay_and_isolation(vault):
    for mode in ("empty", "incomplete"):
        assert not fetch(vault, mode=mode)["written"]
        assert not snapshot(vault)
    paths = set()
    for key, profile in [(WEEK, "work"), (f"{SITE}|2025-03-13|2025-03-19", "work"),
                         (WEEK.replace(SITE, "https://example.org/blog/"), "work"), (WEEK, "team")]:
        path, = fetch(vault, key, profile)["written"]
        paths.add(path)
        note = vault / path
        assert "Clicks: 0" in note.read_text() and "Impressions: 23" in note.read_text()
        assert f'source_profile: "search-console:{profile}"' in note.read_text()
        note.write_bytes(note.read_bytes() + b"\nPersonal edit\n")
        before = snapshot(vault)
        assert fetch(vault, key, profile)["skipped"] == [{"path": path, "reason": "already-fetched"}]
        assert snapshot(vault) == before
    assert len(paths) == 4
    for mode, error in (("denied", "auth"), ("malformed", "provider"), ("empty", None), ("incomplete", None)):
        fetch(vault, WEEK.replace(SITE, "sc-domain:other.org"), mode=mode, error=error)
        assert snapshot(vault) == before


def test_binding_precedence(vault):
    (vault / "projects/blog").mkdir(parents=True)
    fetch(vault, explicit=False, error="PROFILE_UNRESOLVED")
    assert not snapshot(vault)
    (vault / "anatomy/preferences.md").write_text("## Integrations\nsearch-console: personal\n")
    assert fetch(vault, profile="personal", explicit=False)["written"]
    (vault / "projects/projects.md").write_text("---\nconnectors: {search-console: personal}\n---\n")
    (vault / "projects/blog/blog.md").write_text("---\nconnectors: {search-console: team}\n---\n")
    assert fetch(vault, profile="team", explicit=False)["written"]
    assert fetch(vault, profile="work")["written"]

def test_service_account_property_replay_and_failure(vault):
    home = vault.parent
    profile = vault / "anatomy/integrations/search-console/service.md"
    profile.write_text("---\nprovider: search-console\nprofile: service\nsecret: keychain:gilberto/search-console/service\n---\n")
    secret = home / ".config/gilberto/secrets/search-console/service.env"
    key = home / "google.json"
    document = dict(type="service_account", token_uri="https://oauth2.googleapis.com/token", private_key="private-fixture-key")
    key.write_text(json.dumps(document))
    key.chmod(0o600)
    def bind(path):
        value = dict(type="service_account", credential_file=str(path), property=SITE)
        secret.write_text("GILBERTO_SECRET=" + json.dumps(json.dumps(value)))
        secret.chmod(0o600)
    bind(key)
    expected = ["service-account", "www.googleapis.com"]
    path, = fetch(vault, profile="service", expected=expected)["written"]
    note = vault / path
    assert 'source_profile: "search-console:service"' in note.read_text()
    note.write_text(note.read_text() + "\nManual edit\n")
    before = snapshot(vault)
    assert fetch(vault, profile="service", expected=expected)["skipped"]
    fetch(vault, profile="service", mode="refreshDenied", error="auth", expected=["service-account"])
    fetch(vault, profile="service", mode="denied", error="auth", expected=expected)
    fetch(vault, WEEK.replace(SITE, "sc-domain:other.org"), profile="service", error="auth", expected=[])
    fetch(vault, profile="service", mode="transport", error="provider", expected=["service-account"])
    fetch(vault, profile="service", mode="nonposix", error="auth", expected=[])
    key.chmod(0o644)
    fetch(vault, profile="service", error="auth", expected=[])
    key.chmod(0o600)
    key.write_text(json.dumps(dict(document, universe_domain="example.org")))
    fetch(vault, profile="service", error="auth", expected=[])
    key.write_text(json.dumps(dict(document, padding="x" * 70000)))
    fetch(vault, profile="service", error="auth", expected=[])
    key.unlink()
    if hasattr(os, "mkfifo"):
        os.mkfifo(key)
        fetch(vault, profile="service", error="auth", expected=[])
        key.unlink()
    key.write_text(json.dumps(document))
    key.chmod(0o600)
    key.write_text(json.dumps(dict(document, token_uri="https://example.org/token")))
    fetch(vault, profile="service", error="auth", expected=[])
    key.write_text(json.dumps(document))
    link = home / "key-link.json"
    link.symlink_to(key)
    bind(link)
    fetch(vault, profile="service", error="auth", expected=[])
    inside = vault / "no-key.json"
    inside.write_text("{}")
    inside.chmod(0o600)
    bind(inside)
    fetch(vault, profile="service", error="auth", expected=[])
    bind(key)
    key.unlink()
    fetch(vault, profile="service", error="auth", expected=[])
    assert snapshot(vault) == before
