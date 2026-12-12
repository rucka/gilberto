import http.client
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, result, secrets
    from _lib.connector import ConnectorError
    from _lib.url_validate import validate_url
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)


INVALID = "Incomplete Graph response, retry the Page read."


def _auth_error():
    guidance = "Check the Page ID and Page grant, then renew the Page access token and store it for this profile."
    return ConnectorError("auth", reason=guidance, fix=guidance)


def _request(path, token, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ConnectorError("provider", reason="Page read timed out, retry later")
    conn = http.client.HTTPSConnection("graph.facebook.com", timeout=min(15, remaining))
    try:
        conn.request("GET", path, headers={"Authorization": f"Bearer {token}"})
        response = conn.getresponse()
        if response.status == 429:
            raise ConnectorError("rate-limit", reason="Graph rate limit reached, retry later")
        raw = response.read()
    finally:
        conn.close()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = None
    error = payload.get("error") if isinstance(payload, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    if code in (4, 17, 32, 613, 80001):
        raise ConnectorError("rate-limit", reason="Graph rate limit reached, retry later")
    if response.status in (401, 403) or code in (10, 102, 190, 200, 283):
        raise _auth_error()
    if not isinstance(payload, dict):
        raise ConnectorError("provider", reason=INVALID)
    if response.status != 200 or "error" in payload:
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
    return _posts(_args(argv))


def _posts(args):
    deadline = time.monotonic() + 115  # Fetch terminates utilities after 120 seconds.
    try:
        token = secrets.get("meta", args.profile)
    except (ConnectorError, OSError, ValueError):
        raise _auth_error() from None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
        raise _auth_error()
    if _get("me", {"fields": "id"}, token, deadline).get("id") != args.url:
        raise _auth_error()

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


def _item(post, profile):
    if not isinstance(post, dict):
        raise ConnectorError("provider", reason=INVALID)
    key, message = post.get("id"), post.get("message", "")
    if not isinstance(key, str) or not key.strip() or not isinstance(message, str):
        raise ConnectorError("provider", reason=INVALID)
    try:
        link = validate_url(post.get("permalink_url"))
        url = urlsplit(link)
        created = datetime.strptime(post.get("created_time"), "%Y-%m-%dT%H:%M:%S%z").date()
    except (result.MechanicError, TypeError, ValueError):
        raise ConnectorError("provider", reason=INVALID) from None
    if (
        url.scheme != "https"
        or url.netloc not in ("facebook.com", "www.facebook.com", "m.facebook.com")
        or not url.path.strip("/")
        or any(k.lower() == "access_token" for part in (url.query, url.fragment)
               for k, _ in parse_qsl(part, keep_blank_values=True))
    ):
        raise ConnectorError("provider", reason=INVALID)
    # Render untrusted post text as an indented code block.
    literal = message.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\n    ")
    body = f"<{link}>\n\n    {literal}\n"
    markdown = connector.normalize_item(body, link, profile, created=created.isoformat())
    return {"id": key, "markdown": markdown}


def _run(argv, env):
    args = _args(argv)
    return [_item(post, f"meta:{args.profile}") for post in _posts(args)]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
