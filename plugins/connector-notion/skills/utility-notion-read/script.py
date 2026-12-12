import http.client
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)


PAGE_LINK = re.compile(
    r"https://(?:(?:www\.)?notion\.so|[a-z0-9][a-z0-9-]*\.notion\.site)/"
    r"(?:[\w-]+/)?(?:[\w.%-]+-)?"
    r"([a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})"
    r"(?:\?[\w.=&%+-]+)?(?:#[a-f0-9]{32})?", re.IGNORECASE | re.ASCII,
)
SKIP = {
    "child_page", "child_database", "link_to_page", "link_preview", "bookmark",
    "file", "image", "audio", "video", "pdf", "embed",
}


def _get(path, token, deadline):
    headers = {"Authorization": f"Bearer {token}", "Notion-Version": "2026-12-01"}
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ConnectorError("provider", reason="Notion read timed out, retry later")
        conn = http.client.HTTPSConnection("api.notion.com", timeout=min(15, remaining))
        try:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            if response.status == 200:
                data = json.loads(response.read())
                if token in json.dumps(data):
                    raise ConnectorError("provider", reason="remove the exposed Notion token and rotate it")
                return data
            if response.status in (401, 403):
                raise ConnectorError("auth", reason="check the selected Notion token and read permissions")
            if response.status == 404:
                raise ConnectorError("not-found", reason="check the page link and share it with the selected connection")
            if response.status not in (429, 529):
                raise ConnectorError("provider", reason="check Notion availability and retry")
            delay = response.getheader("Retry-After", "")
            if attempt == 2 or not re.fullmatch(r"[0-9]{1,3}", delay) or time.monotonic() + int(delay) >= deadline:
                raise ConnectorError("rate-limit", reason="Notion rate limit reached, retry later")
        finally:
            conn.close()
        time.sleep(int(delay))


def _blocks(parent, token, deadline, seen):
    path = f"/v1/blocks/{parent}/children"
    cursors = set()
    query = ""
    while True:
        batch = _get(path + query, token, deadline)
        if batch["object"] != "list" or not isinstance(batch["results"], list):
            raise ValueError
        for block in batch["results"]:
            key = UUID(block["id"]).hex
            kind = block["type"]
            if block["object"] != "block" or key in seen or not isinstance(block["has_children"], bool):
                raise ValueError
            seen.add(key)
            if kind in SKIP:
                continue
            if not isinstance(block[kind], dict):
                raise ValueError
            yield block
            if block["has_children"]:
                yield from _blocks(key, token, deadline, seen)
        cursor = batch["next_cursor"]
        if batch["has_more"] is False and cursor is None:
            return
        if batch["has_more"] is not True or not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError
        cursors.add(cursor)
        query = "?" + urlencode({"start_cursor": cursor})


def _read(url, profile):
    match = PAGE_LINK.fullmatch(url)
    if not match:
        raise ConnectorError("provider", reason="copy the HTTPS link to one Notion page")
    key = UUID(match[1]).hex
    deadline = time.monotonic() + 115  # Fetch terminates utilities after 120 seconds.
    try:
        token = secrets.get("notion", profile)
    except (ConnectorError, OSError, ValueError):
        raise ConnectorError("auth", reason="store a Notion token for the selected profile") from None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token) or token in url:
        raise ConnectorError("auth", reason="replace the selected Notion token and check the page link")
    try:
        page = _get(f"/v1/pages/{key}", token, deadline)
        if page["object"] != "page" or UUID(page["id"]).hex != key:
            raise ValueError
        return page, list(_blocks(key, token, deadline, {key}))
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise ConnectorError("provider", reason="incomplete Notion page, check the connection and retry") from None
