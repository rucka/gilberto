import io
import json
import logging

import pyrage
import pytest

from _lib import bundle
from _lib.result import MechanicError

ENTRIES = [{"provider": "google", "profile": "learnn", "value": 'p@ss"w\nx'}, {"provider": "slack", "profile": "default", "value": "xoxb-1"}]
PW = "correct horse"


@pytest.fixture(scope="module")
def blob():
    return bundle.encrypt(ENTRIES, PW)


def code(fn):
    with pytest.raises(MechanicError) as e:
        fn()
    return e.value


def test_roundtrip(blob):
    assert blob.startswith(b"age-encryption.org/v1\n-> scrypt ")
    assert bundle.decrypt(blob, PW) == ENTRIES
    assert b"xoxb-1" not in blob and b"learnn" not in blob


def test_wrong_passphrase(blob):
    e = code(lambda: bundle.decrypt(blob, "nope-xyz"))
    assert e.code == "BUNDLE_DECRYPT_FAILED"
    assert "nope-xyz" not in repr(e.as_dict()) and PW not in repr(e.as_dict())


@pytest.mark.parametrize("data", [b"", b"garbage", b"age-encryption.org/v1\n-> scrypt xx\n"])
def test_corrupt(data):
    assert code(lambda: bundle.decrypt(data, PW)).code == "BUNDLE_DECRYPT_FAILED"


def test_truncated(blob):
    assert code(lambda: bundle.decrypt(blob[:-5], PW)).code == "BUNDLE_DECRYPT_FAILED"


def raw(payload):
    return payload if isinstance(payload, bytes) else json.dumps(payload).encode()


def test_payload_checked_after_decrypt():
    e = code(lambda: bundle.decrypt(pyrage.passphrase.encrypt(raw({"version": 2, "entries": []}), PW), PW))
    assert e.code == "BUNDLE_VERSION_UNSUPPORTED"


@pytest.mark.parametrize("version", [2, 0, "1", 1.0, True, None])
def test_unknown_version(version):
    e = code(lambda: bundle.decode(raw({"version": version, "entries": []})))
    assert e.code == "BUNDLE_VERSION_UNSUPPORTED" and e.extra["version"] == version


@pytest.mark.parametrize(
    "payload",
    [
        b"not json",
        b"\xff\xfe",
        [],
        {"version": 1},
        {"version": 1, "entries": {}},
        {"version": 1, "entries": ["x"]},
        {"version": 1, "entries": [{"provider": "google", "profile": "learnn"}]},
        {"version": 1, "entries": [{"provider": "google", "profile": "learnn", "value": ""}]},
        {"version": 1, "entries": [{"provider": "google", "profile": "learnn", "value": 5}]},
        {"version": 1, "entries": [{"provider": "../x", "profile": "learnn", "value": "v"}]},
        {"version": 1, "entries": [{"provider": "google", "profile": "a/b", "value": "v"}]},
        {"version": 1, "entries": [{"provider": "google", "profile": "learnn", "value": "v", "x": 1}]},
        {"version": 1, "entries": [{"provider": "g", "profile": "p", "value": "a"}, {"provider": "g", "profile": "p", "value": "b"}]},
    ],
)
def test_invalid_payload(payload):
    e = code(lambda: bundle.decode(raw(payload)))
    assert e.code == "BUNDLE_INVALID"
    assert '"a"' not in repr(e.as_dict()) and "'v'" not in repr(e.as_dict())


def test_encrypt_validates():
    assert code(lambda: bundle.encrypt([{"provider": "G", "profile": "p", "value": "v"}], PW)).code == "BUNDLE_INVALID"
    assert code(lambda: bundle.encrypt(ENTRIES, "")).code == "PASSPHRASE_REQUIRED"


def test_passphrase_from_env(monkeypatch):
    monkeypatch.setattr(bundle.getpass, "getpass", lambda *a: pytest.fail("tty used"))
    assert bundle.read_passphrase({bundle.ENV: PW}) == PW
    assert code(lambda: bundle.read_passphrase({bundle.ENV: ""})).code == "PASSPHRASE_REQUIRED"


class Tty(io.StringIO):
    def isatty(self):
        return True


def test_passphrase_from_tty(monkeypatch):
    answers = iter([PW, PW, "a", "b", ""])
    prompts = []
    monkeypatch.setattr(bundle.sys, "stdin", Tty())
    monkeypatch.setattr(bundle.getpass, "getpass", lambda p: prompts.append(p) or next(answers))
    assert bundle.read_passphrase({}, confirm=True) == PW
    assert len(prompts) == 2
    assert code(lambda: bundle.read_passphrase({}, confirm=True)).code == "PASSPHRASE_MISMATCH"
    assert code(lambda: bundle.read_passphrase({})).code == "PASSPHRASE_REQUIRED"


def test_no_tty_no_env(monkeypatch):
    monkeypatch.setattr(bundle.sys, "stdin", io.StringIO(PW + "\n"))  # piped stdin is never read
    assert code(lambda: bundle.read_passphrase({})).code == "PASSPHRASE_REQUIRED"


def test_never_logged(blob, monkeypatch, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(bundle.sys, "stdin", Tty())
    monkeypatch.setattr(bundle.getpass, "getpass", lambda p: PW)
    bundle.read_passphrase({}, confirm=True)
    bundle.read_passphrase({bundle.ENV: PW})
    bundle.decrypt(blob, PW)
    errs = [code(lambda: bundle.decrypt(blob, PW + "x")), code(lambda: bundle.decode(raw({"version": 1, "entries": [{"provider": "g", "profile": "p", "value": 5}]})))]
    out = capsys.readouterr()
    text = out.out + out.err + caplog.text + "".join(repr(e.as_dict()) + str(e) for e in errs)
    assert PW not in text and "xoxb-1" not in text
