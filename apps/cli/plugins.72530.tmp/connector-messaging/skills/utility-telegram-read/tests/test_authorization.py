import json
import runpy
import socket
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import frontmatter, secrets
from _lib.connector import ConnectorError

REF = "keychain:gilberto/telegram/work"


@pytest.fixture
def capture(tmp_path, monkeypatch, capsys):
    profile = tmp_path / "anatomy/integrations/telegram/work.md"
    profile.parent.mkdir(parents=True)
    monkeypatch.setenv("GILBERTO_ROOT", str(tmp_path))
    lookups = []

    def missing(provider, name):
        lookups.append((provider, name))
        raise ConnectorError("not-found")

    def no_network(*args, **kwargs):
        pytest.fail("unexpected network access")

    monkeypatch.setattr(secrets, "get", missing)
    monkeypatch.setattr(socket, "create_connection", no_network)

    def run(chat, settings, codes=("auth",)):
        profile.write_text(frontmatter.dump({"provider": "telegram", "profile": "work", **settings}, ""))
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url=telegram://chat/{chat}", "--profile=work"])
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        assert exit.value.code == 1
        assert json.loads(capsys.readouterr().out)["errors"][0]["code"] in codes
        return lookups

    return run


@pytest.mark.parametrize("settings", [
    {}, {"channels": []}, {"channels": "-123"}, {"channels": [123]},
    {"channels": [-1234]}, {"channels": ["-12"]}, {"channels": ["-123other"]},
])
def test_denied_chat_never_reads_secret(capture, settings):
    assert capture("-123", {"secret": REF, **settings}) == []


@pytest.mark.parametrize("chat", ["@public", "-123/4", "1.5"])
def test_non_numeric_chat_cannot_be_authorized(capture, chat):
    assert capture(chat, {"secret": REF, "channels": [chat]}, ("provider", "auth")) == []


@pytest.mark.parametrize("settings", [
    {}, {"secret": "keychain:gilberto/telegram/home"}, {"secret": "keychain:gilberto/slack/work"},
])
def test_requires_matching_secret_reference(capture, settings):
    assert capture("-123", {"channels": [-123], **settings}) == []


@pytest.mark.parametrize("chat", ["-123", "456"])
def test_authorized_chat_with_missing_secret_fails_before_network(capture, chat):
    assert capture(chat, {"channels": [-123, "456"], "secret": REF}) == [("telegram", "work")]
