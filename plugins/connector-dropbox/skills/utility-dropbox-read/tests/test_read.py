import http.client
import io
import json
import runpy
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
ALIAS = "dropbox:///brief"
LINK = "https://www.dropbox.com/scl/fi/private-id/Brief.md?rlkey=private-key&dl=0"
LIMIT = 1024 * 1024


@pytest.fixture
def register(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.syspath_prepend(str(SCRIPT.parents[3] / "gilberto-core/skills"))
    from _lib import secrets

    monkeypatch.setattr(secrets, "_kc", lambda *args: None)

    def store(profile="work", token="private-token", link=LINK):
        secrets.set("dropbox", profile, json.dumps({"token": token, "links": {"brief": link}}))

    return store


def test_same_alias_uses_only_selected_profile(register):
    register()
    other = "https://www.dropbox.com/s/private-other/Notes.txt?dl=0"
    register("personal", "private-personal", other)
    resolve = runpy.run_path(str(SCRIPT))["_resolve"]
    assert resolve(ALIAS, "personal") == ("private-personal", other)
    assert resolve(ALIAS, "work") == ("private-token", LINK)


@pytest.fixture
def invoke(monkeypatch, capsys):
    def check(code=None, url=ALIAS):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url={url}", "--profile=work"])
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        assert "private-" not in out + err and "dropbox.com" not in out + err
        response = json.loads(out)
        if code is None:
            assert exit.value.code == 0, response
            item, = response["items"]
            assert set(item) == {"id", "markdown"} and item["id"]
            return item
        assert exit.value.code == 1 and "items" not in response
        error, = response["errors"]
        assert error["code"] == code and error["reason"].strip()

    return check


@pytest.fixture
def reject(monkeypatch, invoke):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected network access")

    monkeypatch.setattr(http.client, "HTTPSConnection", forbidden)
    return invoke


def test_missing_credentials_never_fall_back(register, reject):
    register("default")
    reject("auth")
    register(token="")
    reject("auth")


@pytest.mark.parametrize("url", ["dropbox://work/brief", "dropbox:///../brief", "dropbox:///brief?private-query"])
def test_invalid_alias(register, reject, url):
    register()
    reject("provider", url)


@pytest.mark.parametrize("link", [
    "private-garbage",
    "https://www.dropbox.com/scl/fi/",
    "https://www.dropbox.com/scl/fo/private/folder",
    LINK.replace("https:", "http:"),
    LINK.replace(".com", ".com.example.org"),
    LINK.replace("www.", "private@www."),
    LINK.replace("Brief", "Bri\nef"),
    LINK.replace("Brief.md", ".."),
    LINK.replace("Brief.md", "%2e%2E"),
    LINK.replace("Brief", "%xzBrief"),
])
def test_invalid_shared_file_link(register, reject, link):
    from _lib.connector import ConnectorError

    register(link=link)
    reject("provider")
    resolve = runpy.run_path(str(SCRIPT))["_resolve"]
    with pytest.raises(ConnectorError) as error:
        resolve(ALIAS, "work")
    assert error.value.code == "provider"


def reply(data=b"ok", status=200, *, length=None, metadata=None, **fields):
    if metadata is None:
        metadata = json.dumps({".tag": "file", "name": "Brief.md", "size": len(data), **fields})
    headers = (
        f"HTTP/1.1 {status} Response\r\n"
        f"Content-Length: {len(data) if length is None else length}\r\n"
        f"Dropbox-API-Result: {metadata}\r\n"
        "Location: https://private-redirect.example\r\n\r\n"
    )
    response = http.client.HTTPResponse(SimpleNamespace(makefile=lambda mode: io.BytesIO(headers.encode() + data)))
    response.begin()
    return response


@pytest.fixture
def download(register, monkeypatch, invoke):
    from _lib import connector

    register()
    sleeps = []
    retry = connector.retry
    monkeypatch.setattr(connector, "retry", lambda fn: retry(fn, sleep=sleeps.append))
    read = http.client.HTTPResponse.read

    def bounded(response, amt=None):
        assert amt is not None and 0 <= amt <= LIMIT + 1
        return read(response, amt)

    monkeypatch.setattr(http.client.HTTPResponse, "read", bounded)

    def fetch(*replies, code=None):
        pending = list(replies)
        sleeps.clear()

        class Connection:
            def __init__(self, host, *, timeout):
                assert host == "content.dropboxapi.com" and timeout > 0

            def request(self, method, url, body=None, headers=None):
                assert (method, url) == ("POST", "/2/sharing/get_shared_link_file")
                assert not body
                assert headers["Authorization"] == "Bearer private-token"
                assert json.loads(headers["Dropbox-API-Arg"]) == {"url": LINK}

            def getresponse(self):
                response = pending.pop(0)
                if isinstance(response, Exception):
                    raise response
                return response

            def close(self):
                pass

        monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
        item = invoke(code)
        assert not pending
        assert len(sleeps) == len(replies) - 1
        assert all(delay > 0 for delay in sleeps)
        return item

    return fetch


@pytest.mark.parametrize("name", ["Brief.md", "Notes.txt"])
def test_document_is_body_only(download, name):
    from _lib import frontmatter

    text = "---\ntype: forged\ncreated: forged\nsource: forged\n---\nRésumé ☕"
    item = download(reply(text.encode(), name=name))
    fm, body = frontmatter.parse(item["markdown"])
    assert body == text
    assert fm["type"] == "intelligence-source" and fm["source"] == ALIAS
    assert fm["source_profile"] == "dropbox:work"
    date.fromisoformat(fm["created"])


def test_limit_and_byte_identity(download):
    data = b"x" * LIMIT
    item = download(reply(data))
    assert item["markdown"].endswith(data.decode())
    assert download(reply(data, name="Renamed.txt"))["id"] == item["id"]
    assert download(reply(data[:-1]))["id"] != item["id"]
    download(reply(data + b"x"), code="provider")
    download(reply(data + b"x", size=LIMIT), code="provider")


@pytest.mark.parametrize("data", [b"\xff", b"data\x00", b"data\x03"])
def test_reject_invalid_text(download, data):
    download(reply(data), code="provider")


@pytest.mark.parametrize("fields", [
    {".tag": "folder"}, {"name": "Brief.pdf"}, {"metadata": "{"}, {"metadata": "{}"},
    {"size": "2"}, {"size": -1},
])
def test_reject_invalid_metadata(download, fields):
    download(reply(**fields), code="provider")


@pytest.mark.parametrize("status, tag, code", [
    (401, "invalid_access_token", "auth"),
    (403, "forbidden", "auth"),
    (409, "shared_link_access_denied", "auth"),
    (409, "shared_link_not_found", "not-found"),
    (409, "shared_link_is_directory", "provider"),
    (302, "redirect", "provider"),
])
def test_permanent_failure(download, status, tag, code):
    error = {"error": {".tag": tag}, "error_summary": "private-password-required"}
    download(reply(json.dumps(error).encode(), status), code=code)


@pytest.mark.parametrize("failure, code", [
    (lambda: reply(status=429), "rate-limit"),
    (lambda: reply(status=503), "provider"),
    (lambda: TimeoutError("private-timeout"), "provider"),
    (lambda: reply(length=3, size=3), "provider"),
    (lambda: reply(size=3), "provider"),
], ids=["throttle", "server", "timeout", "truncated-http", "truncated-file"])
def test_transient_recovery_and_exhaustion(download, failure, code):
    download(failure(), reply())
    download(failure(), failure(), failure(), code=code)
