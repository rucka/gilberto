import os
import re
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import integrations, result, secrets
from _lib.connector import ConnectorError

PERMALINK = re.compile(r"https://www\.linkedin\.com/feed/update/(urn:li:(?:share|ugcPost):[0-9]+)/?")


def _authorize(root, url, profile):
    match = PERMALINK.fullmatch(url)
    if not match:
        raise ConnectorError("provider", reason="Use a direct LinkedIn feed/update link with a share or ugcPost URN")
    try:
        path = integrations.integration_path(root, "linkedin", profile) if profile else None
    except result.MechanicError:
        path = None
    if not path:
        raise ConnectorError("profile-unresolved", reason="Configure the selected profile in anatomy/integrations/linkedin/")

    try:
        config = integrations.validate_integration(path)
        accounts = config.get("accounts")
        scopes = config.get("scopes")
        ref = f"keychain:gilberto/linkedin/{profile}"
        if (config.get("provider") != "linkedin" or config.get("profile") != profile
                or not isinstance(accounts, list) or len(accounts) != 1
                or not isinstance(accounts[0], str) or not re.fullmatch(r"urn:li:organization:[0-9]+", accounts[0])
                or not isinstance(scopes, list) or "r_organization_social" not in scopes
                or config.get("secret") != ref):
            raise ConnectorError("auth")
        token = secrets.resolve(ref)
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise ConnectorError("auth")
    except (result.MechanicError, OSError, ValueError):
        raise ConnectorError("auth", reason="Check the LinkedIn profile, single Page URN, r_organization_social grant and token") from None
    return match[1], accounts[0], token
