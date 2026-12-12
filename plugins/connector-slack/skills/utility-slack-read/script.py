import http.client
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, result, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)


# G IDs can also identify group DMs. Accept only unambiguous channel links.
PERMALINK = re.compile(
    r"(https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.slack\.com/)"
    r"archives/(C[A-Z0-9]{8,})/p([0-9]{10})([0-9]{6})(?:\?([^#]+))?"
)


def _parse_link(url):
    invalid = ConnectorError("provider", reason="copy a Slack channel message link with a C channel ID")
    match = PERMALINK.fullmatch(url)
    if not match:
        raise invalid
    workspace, channel, seconds, fraction, query = match.groups()
    try:
        params = parse_qs(query or "", keep_blank_values=True, strict_parsing=True, max_num_fields=2)
    except ValueError:
        raise invalid from None
    if params.keys() - {"thread_ts", "cid"} or params.get("cid", [channel]) != [channel]:
        raise invalid
    roots = params.get("thread_ts", [f"{seconds}.{fraction}"])
    if len(roots) != 1 or not re.fullmatch(r"[0-9]{10}\.[0-9]{6}", roots[0]):
        raise invalid
    return workspace, channel, roots[0]


def _request(path, token):
    conn = http.client.HTTPSConnection("slack.com", timeout=15)
    try:
        conn.request("GET", path, headers={"Authorization": f"Bearer {token}"})
        response = conn.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", reason="check the selected Slack token and permissions")
        if response.status == 429:
            raise ConnectorError("rate-limit", reason="retry later")
        if response.status != 200:
            raise ConnectorError("provider", reason="check Slack availability and retry")
        data = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise ConnectorError("provider", reason="check the Slack connection and retry") from None
    finally:
        conn.close()
    if not isinstance(data, dict) or not isinstance(data.get("ok"), bool):
        raise ConnectorError("provider", reason="invalid Slack response, retry later")
    return data


def _authorize(url, profile):
    workspace, channel, root = _parse_link(url)
    try:
        token = secrets.get("slack", profile)
    except (ConnectorError, OSError, ValueError):
        raise ConnectorError("auth", reason="store a Slack token for the selected profile") from None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
        raise ConnectorError("auth", reason="replace the selected Slack token")
    auth = _request("/api/auth.test", token)
    team = auth.get("team_id")
    if not auth["ok"] or auth.get("url") != workspace or not isinstance(team, str) or not re.fullmatch(r"T[A-Z0-9]+", team):
        raise ConnectorError("auth", reason="select a valid Slack profile for this workspace")
    return token, team, channel, root


def _run(argv, env):
    parser = result.ArgParser(prog="utility-slack-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="supply --url and --profile") from None
    _authorize(args.url, args.profile)
    return []


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
