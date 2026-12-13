import base64
import json
import re

from _lib import integrations, result, secrets
from _lib.connector import ConnectorError

import reddit_http

_USER = re.compile(r"[A-Za-z0-9_-]{3,20}")
_SECRET = re.compile(r"[!-~]+:[!-~]+")
_TOKEN = re.compile(r"[!-~]+")
_GUIDE = "Check the Reddit profile in anatomy/integrations/reddit/, its single username, and the stored client ID and secret"


def get_token(root, profile):
    """-> (app-only bearer token, User-Agent). Never switches profile. Token and secret never leave memory."""
    try:
        path = integrations.integration_path(root, "reddit", profile) if profile else None
    except result.MechanicError:
        path = None
    if not path:
        raise ConnectorError("profile-unresolved", reason="Configure the selected profile in anatomy/integrations/reddit/", fix=_GUIDE)
    ref = f"keychain:gilberto/reddit/{profile}"
    try:
        config = integrations.validate_integration(path)
        accounts = config.get("accounts")
        if (config.get("provider") != "reddit" or config.get("profile") != profile or config.get("secret") != ref
                or not isinstance(accounts, list) or len(accounts) != 1
                or not isinstance(accounts[0], str) or not _USER.fullmatch(accounts[0])):
            raise ConnectorError("auth")
        try:
            secret = secrets.resolve(ref)
        except ConnectorError as e:
            if e.code != "not-found":
                raise
            raise ConnectorError("profile-unresolved", reason="Store the Reddit client ID and secret for this profile", fix=_GUIDE) from None
        if not isinstance(secret, str) or not _SECRET.fullmatch(secret):
            raise ConnectorError("auth")
    except ConnectorError as e:
        if e.code == "profile-unresolved":
            raise
        raise ConnectorError("auth", reason=_GUIDE, fix=_GUIDE) from None
    except (result.MechanicError, OSError, ValueError):
        raise ConnectorError("auth", reason=_GUIDE, fix=_GUIDE) from None

    agent = f"gilberto:{profile}:v1 (by /u/{accounts[0]})"
    headers = {
        "Authorization": "Basic " + base64.b64encode(secret.encode()).decode(),
        "User-Agent": agent,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    status, data = reddit_http.call("www.reddit.com", "POST", "/api/v1/access_token", headers, "grant_type=client_credentials")
    if status in (401, 403):
        raise ConnectorError("auth", reason=_GUIDE, fix=_GUIDE)
    try:
        payload = json.loads(data) if status == 200 else None
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise ConnectorError("provider", reason="Unexpected Reddit token response, retry later")
    token = payload.get("access_token")
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise ConnectorError("auth", reason=_GUIDE, fix=_GUIDE)
    return token, agent
