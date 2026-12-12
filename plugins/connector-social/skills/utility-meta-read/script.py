import http.client
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, result, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)


AUTH = "Check the selected Page and permissions, then renew the Page access token."
INVALID = "Incomplete Graph response, retry the Page read."


def _request(path, token, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ConnectorError("provider", reason="Page read timed out, retry later")
    conn = http.client.HTTPSConnection("graph.facebook.com", timeout=min(15, remaining))
    try:
        conn.request("GET", path, headers={"Authorization": f"Bearer {token}"})
        response = conn.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", reason=AUTH)
        if response.status == 429:
            raise ConnectorError("rate-limit", reason="Graph rate limit reached, retry later")
        payload = json.loads(response.read())
    finally:
        conn.close()
    if not isinstance(payload, dict):
        raise ConnectorError("provider", reason=INVALID)
    if response.status != 200 or "error" in payload:
        error = payload.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        if code in (10, 102, 190, 200, 283):
            raise ConnectorError("auth", reason=AUTH)
        if code in (4, 17, 32, 613, 80001):
            raise ConnectorError("rate-limit", reason="Graph rate limit reached, retry later")
        raise ConnectorError("provider", reason="Graph request failed, check the Page and retry")
    return payload


def _get(edge, params, token, deadline):
    try:
        path = f"/v27.0/{edge}?{urlencode(params)}"
        return connector.retry(lambda: _request(path, token, deadline))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise ConnectorError("provider", reason="Check Graph connectivity and retry") from None


def _args(argv):
    parser = result.ArgParser(prog="utility-meta-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="supply --url and --profile") from None
    if not re.fullmatch(r"[1-9][0-9]*", args.url) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.profile):
        raise ConnectorError("provider", reason="supply a numeric Page ID and a valid Meta profile")
    return args


def _read(argv, env):
    args = _args(argv)
    deadline = time.monotonic() + 115  # Fetch terminates utilities after 120 seconds.
    try:
        token = secrets.get("meta", args.profile)
    except (ConnectorError, OSError, ValueError):
        raise ConnectorError("auth", reason=AUTH) from None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
        raise ConnectorError("auth", reason=AUTH)
    if _get("me", {"fields": "id"}, token, deadline).get("id") != args.url:
        raise ConnectorError("auth", reason=AUTH)

    params = {"fields": "id,message,created_time,permalink_url"}
    posts, seen = [], set()
    while True:
        page = _get(f"{args.url}/published_posts", params, token, deadline)
        data, paging = page.get("data"), page.get("paging", {})
        if not isinstance(data, list) or not isinstance(paging, dict):
            raise ConnectorError("provider", reason=INVALID)
        if token in json.dumps(data):
            raise ConnectorError("provider", reason="Remove the exposed Page token and rotate it before retrying")
        posts.extend(data)
        if "next" not in paging:
            return posts
        # Graph's next URL can carry credentials. Use only its sibling cursor.
        cursors = paging.get("cursors")
        after = cursors.get("after") if isinstance(cursors, dict) else None
        if not isinstance(after, str) or not after or token in after or after in seen:
            raise ConnectorError("provider", reason=INVALID)
        seen.add(after)
        params["after"] = after
