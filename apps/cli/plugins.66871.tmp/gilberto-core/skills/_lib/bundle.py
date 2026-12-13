"""Secrets migration bundle: JSON {version:1, entries:[{provider, profile, value}]} encrypted whole with age scrypt (passphrase)."""
import getpass
import json
import os
import sys

import pyrage

from .result import MechanicError, log
from .secrets import _SEG

VERSION = 1
ENV = "GILBERTO_BUNDLE_PASSPHRASE"
_FIELDS = {"provider", "profile", "value"}


def _entries(entries):
    """Validated copy; BUNDLE_INVALID names the index, never a value."""
    if type(entries) is not list:  # noqa: E721
        raise MechanicError("BUNDLE_INVALID", reason="entries must be a list")
    seen = set()
    for i, e in enumerate(entries):
        ok = type(e) is dict and set(e) == _FIELDS and all(type(e[k]) is str for k in _FIELDS)  # noqa: E721
        if not ok or not e["value"] or not _SEG.fullmatch(e["provider"]) or not _SEG.fullmatch(e["profile"]):
            raise MechanicError("BUNDLE_INVALID", reason="malformed entry", index=i)
        key = (e["provider"], e["profile"])
        if key in seen:
            raise MechanicError("BUNDLE_INVALID", reason="duplicate entry", index=i)
        seen.add(key)
    return [dict(e) for e in entries]


def _need(passphrase):
    if not passphrase:
        raise MechanicError("PASSPHRASE_REQUIRED", fix=f"set {ENV} or run from a terminal")
    return passphrase


def encrypt(entries, passphrase):
    payload = json.dumps({"version": VERSION, "entries": _entries(entries)}).encode()
    return pyrage.passphrase.encrypt(payload, _need(passphrase))


def decrypt(data, passphrase):
    """-> validated entries; wrong passphrase / not age / truncated -> BUNDLE_DECRYPT_FAILED."""
    try:
        raw = pyrage.passphrase.decrypt(data, _need(passphrase))
    except (pyrage.DecryptError, ValueError, TypeError):
        raise MechanicError("BUNDLE_DECRYPT_FAILED", reason="wrong passphrase or corrupt bundle")
    return decode(raw)


def decode(raw):
    """Plaintext payload -> validated entries."""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise MechanicError("BUNDLE_INVALID", reason="payload is not JSON")
    if type(doc) is not dict:  # noqa: E721
        raise MechanicError("BUNDLE_INVALID", reason="payload must be an object")
    if type(doc.get("version")) is not int or doc["version"] != VERSION:  # noqa: E721
        raise MechanicError("BUNDLE_VERSION_UNSUPPORTED", version=doc.get("version"), supported=[VERSION])
    return _entries(doc.get("entries"))


def read_passphrase(env, confirm=False):
    """`$GILBERTO_BUNDLE_PASSPHRASE`, else a TTY prompt (twice when confirm); never argv, never piped stdin, never logged."""
    if ENV in env:
        return _need(env[ENV])
    if not sys.stdin.isatty():
        _need(None)
    value = _need(getpass.getpass("Bundle passphrase: "))
    if confirm and getpass.getpass("Repeat passphrase: ") != value:
        raise MechanicError("PASSPHRASE_MISMATCH")
    return value


def parse(parser, argv):
    """parse_known_args that never echoes a stray argument: it may be a passphrase."""
    a, extra = parser.parse_known_args(argv)
    if extra:
        raise MechanicError("INVALID_ARGS", detail="unrecognized arguments", flags=[x.split("=", 1)[0] for x in extra if x.startswith("-")])
    return a


def cli(fn, argv, env):
    """fn(argv, env) -> dict printed as JSON, exit 0; MechanicError -> {status:error, errors}, exit 1."""
    try:
        out = fn(sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
    except MechanicError as e:
        log(f"error: {e.code}")
        print(json.dumps({"status": "error", "errors": [e.as_dict()]}))
        return 1
    print(json.dumps(out))
    return 0
