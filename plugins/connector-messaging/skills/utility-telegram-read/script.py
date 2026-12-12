import os
import re
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector, integrations, result, secrets, vault_io
from _lib.connector import ConnectorError


def _authorize(root, profile, chat):
    try:
        path = integrations.integration_path(root, "telegram", profile)
        config = integrations.validate_integration(path) if path else {}
        channels = config.get("channels")
        ref = f"keychain:gilberto/telegram/{profile}"
        if (config.get("provider") != "telegram" or config.get("profile") != profile
                or config.get("secret") != ref or not isinstance(channels, list)
                or chat not in map(str, channels)):
            raise ConnectorError("auth")
        return secrets.resolve(ref)
    except (result.MechanicError, OSError, ValueError):
        raise ConnectorError("auth") from None


def _run(argv, env):
    parser = result.ArgParser(prog="utility-telegram-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    try:
        args = parser.parse_args(argv)
        root = vault_io.vault_root(env)
    except result.MechanicError:
        raise ConnectorError("provider") from None
    match = re.fullmatch(r"telegram://chat/(-?[1-9][0-9]*)", args.url)
    if not match:
        raise ConnectorError("auth")
    _authorize(root, args.profile, match[1])
    return []


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
