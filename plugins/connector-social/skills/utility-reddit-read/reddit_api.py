import json
from urllib.parse import urlencode

from _lib.connector import ConnectorError

import reddit_http

_BAD = "Unexpected Reddit response, retry later"


def confirm_thread(token, agent, community, thread_id):
    """Official lookup -> (id, lowercase community) of the one confirmed thread. Response content is discarded."""
    path = "/api/info?" + urlencode({"id": f"t3_{thread_id}", "raw_json": 1})
    status, data = reddit_http.call("oauth.reddit.com", "GET", path, {"Authorization": f"Bearer {token}", "User-Agent": agent})
    if status == 401:
        raise ConnectorError("auth", reason="Reddit rejected the token, check the profile's client ID and secret")
    if status in (403, 404):
        raise ConnectorError("not-found", reason="Thread is missing, private or restricted")
    if status != 200:
        raise ConnectorError("provider", reason=_BAD)
    try:
        children = json.loads(data)["data"]["children"]
        if not isinstance(children, list):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise ConnectorError("provider", reason=_BAD) from None
    if not children:
        raise ConnectorError("not-found", reason="Thread not found")
    thread = children[0].get("data") if len(children) == 1 and isinstance(children[0], dict) and children[0].get("kind") == "t3" else None
    if not isinstance(thread, dict):
        raise ConnectorError("provider", reason=_BAD)
    if thread.get("removed_by_category") is not None:
        raise ConnectorError("not-found", reason="Thread was removed")
    found = thread.get("subreddit")
    if thread.get("id") != thread_id or not isinstance(found, str) or community not in (None, found.lower()):
        raise ConnectorError("provider", reason="Thread does not match the link")
    return thread_id, found.lower()
