import json
import shutil
from functools import partial

import pytest

from fetch_helpers import SCRIPT, block

CHAT = "telegram://chat/-123"
TOKEN = "123:synthetic-token"
EXPLICIT = block(CHAT, provider="telegram", profile="work")

# Loaded by the installed utility subprocess. Empty PATH forces file-backed secrets.
TRANSPORT = """
import http.client, io, os, socket, time
from pathlib import Path

def blocked(*args, **kwargs):
    raise AssertionError("unexpected network")

def request(conn, method, url, body=None, **kwargs):
    assert (conn.host, conn.port, method, body) == ("api.telegram.org", 443, "GET", None)
    if url != "/bot123:synthetic-token/getUpdates?limit=100&timeout=0":
        raise AssertionError("unexpected Telegram request")
    with (Path.home() / "calls").open("a") as f:
        print("poll", file=f)

def response(conn):
    reply = io.BytesIO(os.environ["REPLY"].encode())
    reply.status = int(os.environ["STATUS"])
    return reply

socket.create_connection = blocked
http.client.HTTPSConnection.request = request
http.client.HTTPSConnection.getresponse = response
time.sleep = lambda _: None
"""


def message(number, text, chat=-123, *, kind="message"):
    return {kind: {"chat": {"id": chat}, "message_id": number, "date": 1704153600, "text": text}}


@pytest.fixture
def telegram(fetch, source, tmp_path, utility):
    installed = tmp_path / ".claude/plugins/installed_plugins.json"
    installed.parent.mkdir(parents=True)
    plugin = shutil.copytree(SCRIPT.parents[3] / "connector-messaging", tmp_path / "cache")
    installed.write_text(json.dumps({"plugins": {"connector-messaging@gilberto": [{"installPath": str(plugin)}]}}))
    (tmp_path / "sitecustomize.py").write_text(TRANSPORT)
    secret = tmp_path / ".config/gilberto/secrets/telegram/work.env"
    secret.parent.mkdir(parents=True)
    secret.write_text(f'GILBERTO_SECRET="{TOKEN}"')
    secret.chmod(0o600)
    source("intelligence", "telegram", EXPLICIT)
    profile = fetch.root / "anatomy/integrations/telegram/work.md"
    profile.parent.mkdir(parents=True)
    profile.write_text(fetch.mod.frontmatter.dump({
        "provider": "telegram", "profile": "work", "channels": [-123, 123],
        "secret": "keychain:gilberto/telegram/work",
    }, ""))
    (fetch.root / "anatomy/plugins.md").write_text("| connector-messaging | 1 | 2026-12-01 | yes | |\n")

    def run(*messages, status=200, attempts=1, exit_code=0):
        calls = tmp_path / "calls"
        calls.write_text("")
        code, out, err = fetch(env={
            "HOME": str(tmp_path), "PATH": "", "PYTHONPATH": str(tmp_path),
            "GILBERTO_UNATTENDED": "1",
            "GILBERTO_CORE_SKILLS": str(SCRIPT.parents[1]), "GILBERTO_UTILITY_PATH": utility.path,
            "STATUS": str(status), "REPLY": json.dumps({
                "ok": status == 200, "result": messages, "description": f"private-payload {TOKEN}",
            }),
        })
        assert calls.read_text().splitlines() == ["poll"] * attempts
        artifacts = "".join(p.read_text() for p in fetch.root.rglob("*") if p.is_file())
        for marker in (TOKEN, "api.telegram.org", "getUpdates", "private-payload"):
            assert marker not in json.dumps(out) + err + artifacts
        assert code == exit_code, out
        return out

    return run


def snapshot(root):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in [*root.glob("_ingest/*.md"), *root.rglob("_state.json")]}


@pytest.mark.parametrize("kind", ["message", "channel_post"])
def test_capture_replay_and_inherited_chat(telegram, fetch, source, kind):
    post = partial(message, kind=kind)
    batch = [
        post(7, "---\ntype: fake\n---\nCaffè ☕"), post(8, "two"), post(7, "other", 123),
        message(10, "ignored edit", kind=f"edited_{kind}"),
    ]
    first = telegram(*batch)
    assert len(first["written"]) == 2
    for path, update in zip(first["written"], batch):
        msg = update[kind]
        assert fetch.mod.frontmatter.parse((fetch.root / path).read_text()) == ({
            "type": "intelligence-source", "source": f"{CHAT}/{msg['message_id']}",
            "created": "2024-01-02", "source_profile": "telegram:work",
        }, msg["text"])
    before = snapshot(fetch.root)
    assert len(before) == 3
    replay = telegram(*batch)
    assert replay["written"] == [] and [s["reason"] for s in replay["skipped"]] == ["already-fetched"] * 2
    assert snapshot(fetch.root) == before
    mixed = telegram(post(7, "edited"), post(9, "new"))
    assert mixed["skipped"] == [{"path": first["written"][0], "reason": "already-fetched"}]
    assert len(mixed["written"]) == 1 and (fetch.root / mixed["written"][0]).read_text().endswith("new")
    after = snapshot(fetch.root)
    assert all(after[p] == old for p, old in before.items() if p.suffix == ".md")
    (fetch.root / "anatomy/preferences.md").write_text("## Integrations\n\ntelegram: work\n")
    source("intelligence", "telegram", block("telegram://chat/123", provider="telegram"))
    other, = telegram(*batch)["written"]
    assert other not in first["written"] and (fetch.root / other).read_text().endswith("other")


@pytest.mark.parametrize("entry,code", [
    (block(CHAT, provider="telegram"), "PROFILE_UNRESOLVED"),
    (block("telegram://chat/-12", provider="telegram", profile="work"), "UTILITY_ERROR"),
])
def test_profile_errors_before_poll(telegram, fetch, source, entry, code):
    source("intelligence", "telegram", entry)
    error, = telegram(attempts=0, exit_code=1)["errors"]
    assert error["code"] == code
    if code == "UTILITY_ERROR":
        assert error["utility_code"] == "auth"
    assert not snapshot(fetch.root)


@pytest.mark.parametrize("missing", ["channels", "secret"])
def test_missing_access_preserves_previous_capture(telegram, fetch, tmp_path, missing):
    telegram(message(1, "first"))
    before = snapshot(fetch.root)
    if missing == "secret":
        (tmp_path / ".config/gilberto/secrets/telegram/work.env").unlink()
    else:
        profile = fetch.root / "anatomy/integrations/telegram/work.md"
        config, _ = fetch.mod.frontmatter.parse(profile.read_text())
        profile.write_text(fetch.mod.frontmatter.dump({**config, "channels": []}, ""))
    error, = telegram(attempts=0, exit_code=1)["errors"]
    assert error["code"] == "UTILITY_ERROR" and error["utility_code"] == "auth"
    assert snapshot(fetch.root) == before


def test_disabled_plugin_stops_polling(telegram, fetch):
    telegram(message(1, "first"))
    before = snapshot(fetch.root)
    (fetch.root / "anatomy/plugins.md").write_text("| connector-messaging | 1 | 2026-12-01 | no | |\n")
    error, = telegram(message(2, "second"), attempts=0, exit_code=1)["errors"]
    assert error["code"] == "UTILITY_ERROR" and error["utility_code"] == "provider"
    assert snapshot(fetch.root) == before


@pytest.mark.parametrize("status,code", [(401, "auth"), (429, "rate-limit"), (409, "provider"), (200, "provider")])
def test_failure_preserves_state_and_continues(telegram, fetch, source, utility, status, code):
    telegram(message(1, "first"))
    before = snapshot(fetch.root)
    source("intelligence", "web", block("https://example.test/rss", type="rss"))
    utility("utility-fetch-rss", [{"id": "article", "markdown": "feed"}])
    out = telegram(message(2, "valid"), message(3, "\ud800"), status=status, attempts=3 if status == 429 else 1, exit_code=1)
    error, = out["errors"]
    assert (error["url"], error["code"], error["utility_code"]) == (CHAT, "UTILITY_ERROR", code)
    path, = out["written"]
    assert (fetch.root / path).read_text() == "feed"
    after = snapshot(fetch.root)
    assert len(after) == len(before) + 2 and before.items() <= after.items()
