import http.client
import json
import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
ALIAS = "dropbox:///brief"
LINK = "https://www.dropbox.com/scl/fi/private-id/Brief.md?rlkey=private-key&dl=0"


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
def reject(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected network access")

    monkeypatch.setattr(http.client, "HTTPSConnection", forbidden)

    def check(code, url=ALIAS):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url={url}", "--profile=work"])
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        assert exit.value.code == 1
        assert "private-" not in out + err and "dropbox.com" not in out + err
        error, = json.loads(out)["errors"]
        assert error["code"] == code and error["reason"].strip()

    return check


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
])
def test_invalid_shared_file_link(register, reject, link):
    register(link=link)
    reject("provider")
