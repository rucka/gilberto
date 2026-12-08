import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import bundle, secrets  # noqa: E402
from _lib.connector import ConnectorError  # noqa: E402
from _lib.result import ArgParser, MechanicError  # noqa: E402

_PROFILE = re.compile(rf"({secrets._SEG.pattern}):({secrets._SEG.pattern})")


def _args(argv):
    p = ArgParser(prog="utility-secrets-import", allow_abbrev=False, add_help=False)
    p.add_argument("--in", dest="src", required=True)
    p.add_argument("--profile")
    p.add_argument("--force", action="store_true")
    a = bundle.parse(p, argv)
    if a.profile is not None and not _PROFILE.fullmatch(a.profile):
        raise MechanicError("INVALID_ARGS", detail="--profile must be <provider>:<profile>", input=a.profile)
    return a


def _current(provider, profile):
    try:
        return secrets.get(provider, profile)
    except ConnectorError as e:
        if e.code == "not-found":
            return None
        raise


def _run(argv, env):
    a = _args(argv)
    try:
        with open(a.src, "rb") as f:
            data = f.read()
    except OSError as e:
        raise MechanicError("BUNDLE_UNREADABLE", path=a.src, reason=e.strerror)
    entries = bundle.decrypt(data, bundle.read_passphrase(env))
    if a.profile:
        entries = [e for e in entries if f"{e['provider']}:{e['profile']}" == a.profile]
        if not entries:
            raise MechanicError("PROFILE_NOT_IN_BUNDLE", profile=a.profile)
    plan = {"imported": [], "overwritten": [], "skipped": [], "conflicts": []}
    for e in entries:  # plan fully before any write
        cur = _current(e["provider"], e["profile"])
        kind = "imported" if cur is None else "skipped" if cur == e["value"] else "overwritten" if a.force else "conflicts"
        plan[kind].append(e)
    names = {k: sorted(f"{e['provider']}:{e['profile']}" for e in v) for k, v in plan.items()}
    if names["conflicts"]:
        raise MechanicError("CONFLICT", conflicts=names["conflicts"], fix="nothing imported: re-run with --force to overwrite, or --profile to pick one")
    for e in plan["imported"] + plan["overwritten"]:
        secrets.set(e["provider"], e["profile"], e["value"])
    return {"status": "ok", "imported": names["imported"], "overwritten": names["overwritten"], "skipped": names["skipped"]}


def main(argv=None, env=None):
    return bundle.cli(_run, argv, env)


if __name__ == "__main__":
    sys.exit(main())
