import http.client
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, integrations, result, secrets, vault_io
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

PROVIDER = "email-marketing"
COUNTERS = {
    "sendAmt": "Sends",
    "uniqueOpens": "Unique opens",
    "subscriberClicks": "Unique clickers",
    "unsubscribes": "Unsubscribes",
    "totalBounces": "Bounces",
}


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
    alias = _account(root, profile)
    host, key = _credentials(profile, alias)
    path = f"/api/3/campaigns/{campaign_id}"
    metadata = connector.retry(lambda: _get(host, key, path))
    campaign = metadata.get("campaign")
    if (not isinstance(campaign, dict) or str(campaign.get("id")) != campaign_id
            or str(campaign.get("status")) != "5"):
        raise ConnectorError("provider")
    name = campaign.get("name")
    if not isinstance(name, str) or not name.strip() or key in name:
        raise ConnectorError("provider")
    # Keep headings single-line and free of C0/C1 controls, bidi formatting and lone surrogates.
    if re.search(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff]", name):
        raise ConnectorError("provider")
    totals = connector.retry(lambda: _get(host, key, path + "/reportTotals"))
    return alias, campaign, totals


def _snapshot(alias, campaign, totals):
    try:
        sent = datetime.fromisoformat(campaign.get("sdate"))
    except (TypeError, ValueError):
        raise ConnectorError("provider") from None
    campaign_id = str(campaign["id"])
    if (sent.tzinfo is None or str(totals.get("campaignId", campaign_id)) != campaign_id
            or str(totals.get("status", 5)) != "5" or COUNTERS.keys() - totals.keys()):
        raise ConnectorError("provider")
    name = re.sub(r"([\\\[\]<>*_~`])", r"\\\1", campaign["name"])
    lines = [
        f"# {name}", "", f"Account: {alias}", f"Campaign ID: {campaign_id}",
        f"Sent: {sent.isoformat()}", f"Captured: {datetime.now(timezone.utc).isoformat()}",
        "", "## Lifetime (bots included)", "",
    ]
    for field, label in COUNTERS.items():
        value = totals[field]
        if value is not None and (type(value) is not int or value < 0):
            raise ConnectorError("provider")
        lines.append(f"- {label}: {value if value is not None else 'unavailable'}")
    return "\n".join(lines) + "\n"


def _run(argv, env):
    parser = result.ArgParser(prog="utility-email-marketing-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    try:
        args = parser.parse_args(argv)
        root = vault_io.vault_root(env)
    except result.MechanicError:
        raise ConnectorError("provider") from None
    alias, campaign, totals = read_campaign(root, args.url, args.profile)
    profile = f"{PROVIDER}:{args.profile}"
    markdown = connector.normalize_item(_snapshot(alias, campaign, totals), args.url, profile)
    return [{"id": f"{profile}:{campaign['id']}", "markdown": markdown}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
