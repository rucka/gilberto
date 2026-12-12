import json
import os
import re
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, result, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

_FILE_LINK = re.compile(
    r"https://(?:www\.)?dropbox\.com/(?:scl/fi|s)/[A-Za-z0-9_-]+/"
    r"[^/?#\\\s]+(?:\?[^#\\\s]+)?"
)


def _resolve(url, profile):
    alias = re.fullmatch(r"dropbox:///([a-z0-9][a-z0-9_-]*)", url)
    if not alias:
        raise ConnectorError("provider", reason="use a registered alias like dropbox:///brief")
    if not profile or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", profile):
        raise ConnectorError("profile-unresolved", reason="select a Dropbox profile")
    try:
        secret = json.loads(secrets.get("dropbox", profile))
        token = secret["token"]
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise ValueError
    except (ConnectorError, OSError, TypeError, KeyError, ValueError):
        raise ConnectorError("auth", reason="register a Dropbox token for this profile") from None
    links = secret.get("links")
    link = links.get(alias[1]) if isinstance(links, dict) else None
    if not isinstance(link, str) or not link.isprintable() or not _FILE_LINK.fullmatch(link):
        raise ConnectorError("provider", reason="register a Dropbox shared file link for this alias")
    return token, link


def _run(argv, env):
    parser = result.ArgParser(prog="utility-dropbox-read")
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="supply --url and --profile") from None
    _resolve(args.url, args.profile)
    raise ConnectorError("provider", reason="Dropbox download unavailable")


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
