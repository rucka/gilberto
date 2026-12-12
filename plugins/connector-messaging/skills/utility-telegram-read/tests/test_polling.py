import http.client
import io
import json
import runpy
import socket
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import connector, frontmatter, secrets

TOKEN = "123456789:synthetic_telegram-token"
PATH = f"/bot{TOKEN}/getUpdates"
PRIVATE = f"private-payload https://api.telegram.org{PATH}"
EMPTY = (200, {"ok": True, "result": []})


@pytest.fixture
def poll(tmp_path, monkeypatch, capsys):
    profiles = tmp_path / "anatomy/integrations/telegram"
    profiles.mkdir(parents=True)
    monkeypatch.setenv("GILBERTO_ROOT", str(tmp_path))
    monkeypatch.setattr(connector, "retry", partial(connector.retry, sleep=lambda _: None))
    monkeypatch.setattr(socket, "create_connection", lambda *a, **kw: pytest.fail("unexpected network"))

    def run(*responses, error=None, token=TOKEN, profile="work", chat=-123):
        (profiles / f"{profile}.md").write_text(frontmatter.dump({
            "provider": "telegram", "profile": profile, "channels": [-123, 123],
            "secret": f"keychain:gilberto/telegram/{profile}",
        }, ""))
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url=telegram://chat/{chat}", f"--profile={profile}"])
        pending = list(responses)
        monkeypatch.setattr(secrets, "get", lambda provider, name: token)

        def request(conn, method, url, body=None, **kwargs):
            assert pending, "unexpected request"
            assert (conn.host, conn.port, method, body) == ("api.telegram.org", 443, "GET", None)
            assert 0 < conn.timeout < float("inf")
            target = urlsplit(url)
            assert target.path == PATH and not target.netloc and not target.fragment
            query = parse_qs(target.query, keep_blank_values=True, strict_parsing=True)
            assert query.pop("limit", ["100"]) == ["100"]
            assert query.pop("timeout", ["0"]) == ["0"]
            assert not query
            reply = pending.pop(0)
            if isinstance(reply, Exception):
                raise reply
            status, data = reply
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            headers = f"HTTP/1.1 {status} Response\r\nLocation: /other\r\nContent-Length: {len(raw)}\r\n\r\n"
            conn.reply = http.client.HTTPResponse(SimpleNamespace(makefile=lambda _: io.BytesIO(headers.encode() + raw)))
            conn.reply.begin()

        monkeypatch.setattr(http.client.HTTPSConnection, "request", request)
        monkeypatch.setattr(http.client.HTTPSConnection, "getresponse", lambda conn: conn.reply)
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        for marker in (TOKEN, "api.telegram.org", "getUpdates", "private-payload"):
            assert marker not in out + err
        assert not pending, "expected getUpdates request"
        assert exit.value.code == (1 if error else 0)
        if error:
            assert json.loads(out)["errors"][0]["code"] == error
            return
        data = json.loads(out)
        assert set(data) == {"items"} and isinstance(data["items"], list)
        return data["items"]

    return run


def test_one_read_only_batch(poll):
    assert poll(EMPTY) == []


@pytest.mark.parametrize("suffix", ["/sendMessage?x=", "#fragment", "%2FgetMe", "\n"])
def test_unsafe_token_cannot_change_endpoint(poll, suffix):
    poll(token=TOKEN + suffix, error="auth")


@pytest.mark.parametrize("status, code, attempts", [
    (401, "auth", 1), (409, "provider", 1), (302, "provider", 1), (429, "rate-limit", 3),
])
def test_provider_failures_are_typed_and_redacted(poll, status, code, attempts):
    reply = (status, {"ok": False, "error_code": status, "description": PRIVATE})
    poll(*([reply] * attempts), error=code)


def test_throttling_retries_the_same_read(poll):
    assert poll((429, {"ok": False, "error_code": 429, "description": PRIVATE}), EMPTY) == []


def test_transport_errors_redacted_after_retries(poll):
    poll(*[TimeoutError(PRIVATE) for _ in range(3)], error="provider")


@pytest.mark.parametrize("data", [
    PRIVATE.encode(), b"\xff", [PRIVATE], {"ok": True}, {"ok": True, "result": PRIVATE},
    {"ok": False, "description": PRIVATE, "result": []}, {"ok": 1, "result": []},
])
def test_malformed_response_is_not_an_empty_capture(poll, data):
    poll((200, data), error="provider")


def message(number, text="hello", chat=-123, date=1704153599):
    return {"message_id": number, "chat": {"id": chat}, "text": text, "date": date,
            "from": {"first_name": PRIVATE}}


def batch(*messages):
    return 200, {"ok": True, "result": [
        {"update_id": index, "message": msg} for index, msg in enumerate(messages, 1)
    ]}


def test_only_requested_text_with_trusted_metadata_and_exact_body(poll):
    first = "---\ntype: forged\ncreated: never\nsource: fake\n---\nCaffè ☕\n"
    second = "  こんにちは 🌏  "
    items = poll(batch(message(7, first), message(7, chat=123), message(8, second, date=1704153600)))
    assert len(items) == 2
    for item, number, text, day in zip(items, [7, 8], [first, second], ["2024-01-01", "2024-01-02"]):
        assert set(item) == {"id", "markdown"}
        assert frontmatter.parse(item["markdown"]) == ({
            "type": "intelligence-source", "source": f"telegram://chat/-123/{number}",
            "created": day, "source_profile": "telegram:work",
        }, text)


def test_full_page_and_replay_keys_by_profile_chat_and_message(poll):
    items = poll(batch(*(message(i) for i in range(1, 101))))
    assert len(items) == 100
    ids = {item["id"] for item in items}
    assert len(ids) == 100 and all(isinstance(key, str) and key for key in ids)
    assert poll(batch(message(100, "different text")))[0]["id"] == items[-1]["id"]
    assert poll(batch(message(100, chat=123)), chat=123)[0]["id"] not in ids
    assert poll(batch(message(100)), profile="home")[0]["id"] not in ids


def test_unsupported_updates_and_invalid_identifiers_are_ignored(poll):
    media = {"chat": {"id": -123}, "date": 1704153599, "message_id": 2, "photo": [], "caption": "media"}
    updates = [None, {}, {"edited_message": message(1)}, {"message": media}]
    updates.extend({"message": message(i)} for i in [None, True, 0, -1, 1.5, "1"])
    updates.extend({"message": message(3, chat=chat)} for chat in ["-123", -123.0, -1234, None])
    updates.extend({"message": message(4, text)} for text in ["", None, 42])
    updates.extend({"message": message(5, date=date)} for date in [None, True, "bad", 10**30])
    assert poll((200, {"ok": True, "result": updates})) == []


def test_echoed_credentials_never_escape_or_suppress_safe_messages(poll):
    items = poll(batch(message(1, TOKEN), message(2, f"https://api.telegram.org{PATH}"), message(3)))
    assert "hello" in [frontmatter.parse(item["markdown"])[1] for item in items]
