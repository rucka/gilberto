import http.client
import json
import os
import re
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector, integrations, result, secrets, vault_io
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


def _read_post(urn, token):
    headers = {
        "Authorization": f"Bearer {token}",
        "LinkedIn-Version": "202611",
        "X-Restli-Protocol-Version": "2.0.0",
    }
    with closing(http.client.HTTPSConnection("api.linkedin.com", timeout=15)) as conn:
        conn.request("GET", "/rest/posts/" + quote(urn, safe=""), headers=headers)
        with closing(conn.getresponse()) as response:
            if response.status in (401, 403):
                raise ConnectorError("auth", reason="Check the LinkedIn token, r_organization_social grant and Page role")
            if response.status != 200:
                raise ConnectorError({404: "not-found", 429: "rate-limit"}.get(response.status, "provider"))
            return json.load(response)


def _confirm_publication(urn, page, token):
    try:
        post = connector.retry(lambda: _read_post(urn, token))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise ConnectorError("provider") from None
    if (not isinstance(post, dict) or post.get("id") != urn
            or post.get("author") != page or post.get("lifecycleState") != "PUBLISHED"):
        raise ConnectorError("provider")


def _run(argv, env):
    parser = result.ArgParser(prog="utility-linkedin-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
        root = vault_io.vault_root(env)
    except result.MechanicError:
        raise ConnectorError("provider", reason="Expected --url and --profile in a vault") from None
    urn, page, token = _authorize(root, args.url, args.profile)
    _confirm_publication(urn, page, token)
    body = f"# LinkedIn post\n\n<{args.url}>\n\n## Notes\n\n"
    return [{"id": f"linkedin:{args.profile}:{urn}",
             "markdown": connector.normalize_item(body, args.url, f"linkedin:{args.profile}")}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
