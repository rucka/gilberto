import http.client
import json
import os
import re
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, integrations, result, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

PROVIDER = "email-marketing"


def _account(root, profile):
    try:
        path = integrations.integration_path(root, PROVIDER, profile)
        config = integrations.validate_integration(path) if path else {}
    except result.MechanicError:
        raise ConnectorError("provider") from None
    if config.get("provider") != PROVIDER or config.get("profile") != profile:
        raise ConnectorError("provider")
    if config.get("secret") != f"keychain:gilberto/{PROVIDER}/{profile}":
        raise ConnectorError("provider")
    accounts = config.get("accounts")
    if not isinstance(accounts, list) or len(accounts) != 1:
        raise ConnectorError("provider")
    alias = accounts[0]
    if not isinstance(alias, str) or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", alias):
        raise ConnectorError("provider")
    return alias


def _credentials(profile, alias):
    host = f"{alias}.api-us1.com"
    try:
        secret = json.loads(secrets.get(PROVIDER, profile))
    except (ConnectorError, OSError, TypeError, ValueError, RecursionError):
        raise ConnectorError("auth") from None
    if not isinstance(secret, dict) or secret.get("url") not in (f"https://{host}", f"https://{host}/"):
        raise ConnectorError("auth")
    key = secret.get("key")
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]+", key):
        raise ConnectorError("auth")
    return host, key


def _get(host, key, path):
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        conn.request("GET", path, headers={"Api-Token": key})
        response = conn.getresponse()
        if response.status != 200:
            codes = {401: "auth", 403: "auth", 404: "not-found", 429: "rate-limit"}
            raise ConnectorError(codes.get(response.status, "provider"))
        data = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise ConnectorError("provider") from None
    finally:
        conn.close()
    if not isinstance(data, dict):
        raise ConnectorError("provider")
    return data


def read_campaign(root, url, profile):
    match = re.fullmatch(r"activecampaign:([1-9][0-9]*)", url)
    if not match:
        raise ConnectorError("provider")
    campaign_id = match[1]
    host, key = _credentials(profile, _account(root, profile))
    path = f"/api/3/campaigns/{campaign_id}"
    metadata = connector.retry(lambda: _get(host, key, path))
    campaign = metadata.get("campaign")
    if (not isinstance(campaign, dict) or str(campaign.get("id")) != campaign_id
            or str(campaign.get("status")) != "5"):
        raise ConnectorError("provider")
    totals = connector.retry(lambda: _get(host, key, path + "/reportTotals"))
    return campaign, totals
