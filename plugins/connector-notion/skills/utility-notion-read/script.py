import datetime
import http.client
import json
import os
import re
import sys
import textwrap
import time
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, integrations, result, secrets, vault_io
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)


PAGE_LINK = re.compile(
    r"https://(?:app\.notion\.com/p/"
    r"|(?:(?:www\.)?notion\.so|[a-z0-9][a-z0-9-]*\.notion\.site)/"
    r"(?:[\w-]+/)?(?:[\w.%-]+-)?)"
    r"([a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})"
    r"(?:\?[\w.=&%+-]+)?(?:#[a-f0-9]{32})?", re.IGNORECASE | re.ASCII,
)
SKIP = {
    "child_page", "child_database", "link_to_page", "link_preview", "bookmark",
    "file", "image", "audio", "video", "pdf", "embed",
}
TEXT = {
    "paragraph", "heading_1", "heading_2", "heading_3", "bulleted_list_item",
    "numbered_list_item", "to_do", "toggle", "quote", "callout",
}


def _get(path, token, deadline, body=None):
    headers = {"Authorization": f"Bearer {token}", "Notion-Version": "2026-12-01"}
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ConnectorError("provider", reason="Notion read timed out, retry later")
        conn = http.client.HTTPSConnection("api.notion.com", timeout=min(15, remaining))
        try:
            if body is None:
                conn.request("GET", path, headers=headers)
            else:
                conn.request("POST", path, body=json.dumps(body), headers={**headers, "Content-Type": "application/json"})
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
            if kind in TEXT or kind == "table_row":
                cells = block[kind]["cells"] if kind == "table_row" else [block[kind]["rich_text"]]
                if not isinstance(cells, list) or not all(isinstance(cell, list) for cell in cells):
                    raise ValueError
                text = " ".join("".join(span["plain_text"] for span in cell) for cell in cells if cell)
                if token in text:
                    raise ConnectorError("provider", reason="remove the exposed Notion token and rotate it")
                yield {"id": block["id"], "text": text}
            if block["has_children"]:
                yield from _blocks(key, token, deadline, seen)
        cursor = batch["next_cursor"]
        if batch["has_more"] is False and cursor is None:
            return
        if batch["has_more"] is not True or not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError
        cursors.add(cursor)
        query = "?" + urlencode({"start_cursor": cursor})


def _page_id(url):
    match = PAGE_LINK.fullmatch(url)
    if not match:
        raise ConnectorError("provider", reason="copy the HTTPS link to one Notion page")
    return UUID(match[1]).hex


def _token(profile, url=""):
    try:
        token = secrets.get("notion", profile)
    except (ConnectorError, OSError, ValueError):
        raise ConnectorError("auth", reason="store a Notion token for the selected profile") from None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token) or token in url:
        raise ConnectorError("auth", reason="replace the selected Notion token and check the page link")
    return token


def _read(url, profile):
    key = _page_id(url)
    deadline = time.monotonic() + 115  # Fetch terminates utilities after 120 seconds.
    token = _token(profile, url)
    try:
        page = _get(f"/v1/pages/{key}", token, deadline)
        if page["object"] != "page" or UUID(page["id"]).hex != key:
            raise ValueError
        return page, list(_blocks(key, token, deadline, {key}))
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise ConnectorError("provider", reason="incomplete Notion page, check the connection and retry") from None


MAX_WINDOW_PAGES = 20
WINDOW_ERRORS = (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError)


def _instant(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(datetime.timezone.utc)


def _window_pages(start, end, token, deadline):
    """Pages shared with the connection last edited in [start, end), newest first, bounded."""
    body = {"filter": {"property": "object", "value": "page"}, "sort": {"direction": "descending", "timestamp": "last_edited_time"}, "page_size": 100}
    found, cursors = [], set()
    while True:
        batch = _get("/v1/search", token, deadline, body)
        if batch["object"] != "list" or not isinstance(batch["results"], list):
            raise ValueError
        for page in batch["results"]:
            stamp = page["last_edited_time"]
            if not isinstance(stamp, str):
                raise ValueError
            edited = _instant(stamp)
            if edited < start:
                return found
            if edited < end and page["object"] == "page" and page.get("in_trash") is not True and page.get("archived") is not True:
                found.append(page)
                if len(found) == MAX_WINDOW_PAGES:
                    return found
        cursor = batch["next_cursor"]
        if not batch["has_more"]:
            return found
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError
        cursors.add(cursor)
        body = {**body, "start_cursor": cursor}


WINDOW_LINK = re.compile(r"https://(?:app\.notion\.com|(?:www\.)?notion\.so|[a-z0-9][a-z0-9-]*\.notion\.site)/[\w./%-]+", re.IGNORECASE | re.ASCII)


def _window_key(page):
    """Page id from the API; its url must be a Notion HTTPS link ending in that id (slugs allowed)."""
    key = UUID(page["id"]).hex
    link = page["url"]
    if not isinstance(link, str) or not WINDOW_LINK.fullmatch(link) or not link.replace("-", "").lower().endswith(key):
        raise ValueError
    return key


def _title(page):
    for prop in page["properties"].values():
        if isinstance(prop, dict) and prop.get("type") == "title":
            return " ".join("".join(span["plain_text"] for span in prop["title"]).split())[:120]
    return ""


def _window(day, start, end, profile):
    token = _token(profile)
    deadline = time.monotonic() + 115
    items = []
    try:
        for page in _window_pages(start, end, token, deadline):
            key = _window_key(page)
            blocks = list(_blocks(key, token, deadline, {key}))
            try:
                points = _summary(blocks)
            except ConnectorError:
                points = ""
            title = _title(page)
            body = f"[Open in Notion]({page['url']})\n\n" + (f"**{title}**\n\n" if title else "") + (points + "\n" if points else "")
            items.append({"id": key, "revision": page["last_edited_time"], "url": page["url"],
                          "markdown": connector.normalize_item(body, page["url"], f"notion:{profile}", created=day)})
    except WINDOW_ERRORS:
        raise ConnectorError("provider", reason="incomplete Notion search, check the connection and retry") from None
    return items


def _excerpt(text, width):
    point = textwrap.shorten(text, width=width, placeholder="…")
    return text[:width - 1] + "…" if point == "…" else point


def _partial_point(text):
    words = text.split()
    if len(words) == 1:
        return text[:len(text) * 2 // 3] + "…" if len(text) > 1 else "Single character"

    # Shorten context before the conclusion, sparing negations and numeric values.
    context = [
        i for i, word in enumerate(words[:-1])
        if len(word) > 1 and not re.search(r"\d", word)
        and not re.fullmatch(r"no|not|non|never|cannot|\w+n['’]t", word, re.IGNORECASE)
    ]
    conclusion = words[-1].rstrip(".!?")
    if context or len(conclusion) < 2 or re.search(r"\d", conclusion):
        i = max(context or range(len(words) - 1), key=lambda i: len(words[i]))
        words[i] = words[i][:len(words[i]) * 2 // 3] + "…"
    else:
        words[-1] = conclusion[:-1] + "…"
    return " ".join(words)


def _summary(blocks):
    points = []
    complete = True
    for block in blocks:
        text = block["text"].strip()
        if not text:
            continue
        lead = re.split(r"(?<=[.!?])\s+|[\r\n]", text, maxsplit=1)[0]
        point = _excerpt(lead, 160)
        if point != " ".join(text.split()):
            complete = False
        if point not in points:
            if len(points) == 4:
                complete = False
                break
            points.append(point)
    if not points:
        raise ConnectorError("provider", reason="check the page contains readable text and retry")
    if complete:
        points[0] = _partial_point(points[0])
    # Keep page excerpts literal, even if they contain Markdown or HTML.
    return "\n".join(f"    • {point}" for point in points)


def _run(argv, env):
    parser = result.ArgParser(prog="utility-notion-read", allow_abbrev=False)
    parser.add_argument("--url")
    parser.add_argument("--window")
    parser.add_argument("--window-start")
    parser.add_argument("--window-end")
    parser.add_argument("--profile", required=True)
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="supply --url or --window, and --profile") from None
    if bool(args.url) == bool(args.window):
        raise ConnectorError("provider", reason="supply exactly one of --url or --window")
    if args.window:
        try:
            day = datetime.date.fromisoformat(args.window)
            if bool(args.window_start) != bool(args.window_end):
                raise ValueError
            start, end = (_instant(args.window_start), _instant(args.window_end)) if args.window_start else (
                datetime.datetime.combine(day, datetime.time.min, datetime.timezone.utc),
                datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time.min, datetime.timezone.utc))
            if start >= end:
                raise ValueError
        except ValueError:
            raise ConnectorError("provider", reason="--window must be YYYY-MM-DD, with optional ordered --window-start/--window-end instants") from None
    elif args.window_start or args.window_end:
        raise ConnectorError("provider", reason="--window-start and --window-end need --window")
    else:
        key = _page_id(args.url)
    try:
        root = vault_io.vault_root(env)
        integrations.resolve_scope(root, "notion", args.profile, required=True)
    except (result.MechanicError, OSError, ValueError):
        raise ConnectorError("provider", reason="check GILBERTO_ROOT and bind the Notion profile to one reference scope") from None
    if args.window:
        return _window(args.window, start, end, args.profile)
    _, blocks = _read(args.url, args.profile)
    body = f"[Open in Notion]({args.url})\n\n{_summary(blocks)}\n"
    return [{"id": key, "markdown": connector.normalize_item(body, args.url, f"notion:{args.profile}")}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
