import http.client
import json
import os
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, diary_day, result, secrets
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


def _request(method, path, token, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ConnectorError("provider", reason="Slack read timed out, retry later")
    conn = http.client.HTTPSConnection("slack.com", timeout=min(15, remaining))
    try:
        conn.request(method, path, headers={"Authorization": f"Bearer {token}"})
        response = conn.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", reason="check the selected Slack token and permissions")
        if response.status == 429:
            delay = response.getheader("Retry-After", "")
            if not re.fullmatch(r"[1-9][0-9]{0,2}", delay) or time.monotonic() + int(delay) >= deadline:
                raise ConnectorError("rate-limit", reason="Slack rate limit reached, retry later")
            return int(delay)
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


def _call(method, path, token, deadline):
    while True:
        data = _request(method, path, token, deadline)
        if isinstance(data, dict):
            return data
        time.sleep(data)


def _authorize(url, profile, deadline=None):
    workspace, channel, root = _parse_link(url)
    try:
        token = secrets.get("slack", profile)
    except (ConnectorError, OSError, ValueError):
        raise ConnectorError("auth", reason="store a Slack token for the selected profile") from None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
        raise ConnectorError("auth", reason="replace the selected Slack token")
    auth = _call("POST", "/api/auth.test", token, deadline if deadline is not None else time.monotonic() + 115)
    team = auth.get("team_id")
    if not auth["ok"] or auth.get("url") != workspace or not isinstance(team, str) or not re.fullmatch(r"T[A-Z0-9]+", team):
        raise ConnectorError("auth", reason="select a valid Slack profile for this workspace")
    return token, team, channel, root


def _thread(token, channel, root, deadline, max_pages=None):
    params = {"channel": channel, "ts": root, "limit": 200}
    cursors = set()
    messages = {}
    invalid = ConnectorError("provider", reason="incomplete Slack thread, retry the original link")
    while True:
        if max_pages and len(cursors) == max_pages:
            raise ConnectorError("provider", reason="Slack thread exceeds the journal read limit")
        page = _call("GET", "/api/conversations.replies?" + urlencode(params), token, deadline)
        if not page["ok"]:
            error = page.get("error")
            if error in ("channel_not_found", "thread_not_found", "message_not_found"):
                raise ConnectorError("not-found", reason="check that the channel and thread still exist")
            if error in ("missing_scope", "not_in_channel", "invalid_auth", "token_revoked", "token_expired", "no_permission"):
                raise ConnectorError("auth", reason="check Slack history scopes and channel access")
            if error == "ratelimited":
                raise ConnectorError("rate-limit", reason="Slack rate limit reached, retry later")
            raise ConnectorError("provider", reason="Slack read failed, check the thread link and retry")
        batch = page.get("messages")
        metadata = page.get("response_metadata", {})
        if not isinstance(batch, list) or not batch or not isinstance(metadata, dict):
            raise invalid
        for message in batch:
            if not isinstance(message, dict):
                raise invalid
            ts = message.get("ts")
            if not isinstance(ts, str) or not re.fullmatch(r"[0-9]{10}\.[0-9]{6}", ts):
                raise invalid
            if ts < root or ts in messages or message.get("thread_ts", root) != root:
                raise invalid
            messages[ts] = message
        cursor = metadata.get("next_cursor", "")
        if not isinstance(cursor, str) or cursor in cursors or (page.get("has_more") and not cursor):
            raise invalid
        if not cursor:
            break
        cursors.add(cursor)
        params["cursor"] = cursor
    if root not in messages or messages[root].get("reply_count", len(messages) - 1) != len(messages) - 1:
        raise invalid
    return [messages[ts] for ts in sorted(messages)]


def _render(message):
    author = message.get("user") or message.get("bot_id")
    text = message.get("text")
    if not isinstance(author, str) or not re.fullmatch(r"[A-Z0-9]+", author) or not isinstance(text, str):
        raise ConnectorError("provider", reason="invalid Slack message, retry the thread")
    literal = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\n    ")
    return f"{author} · {message['ts']}\n\n    {literal}"


def _journal_items(messages, window, workspace, team, channel):
    start, end = window
    rows = []
    bad = ConnectorError("provider", reason="incomplete or oversized Slack journal data")
    for message in messages:
        ts = message["ts"]
        edited = message.get("edited")
        revision = ts if edited is None else edited.get("ts") if isinstance(edited, dict) else None
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9]{10}\.[0-9]{6}", revision) or revision < ts:
            raise bad
        instant = datetime.fromtimestamp(int(revision.split(".")[0]), timezone.utc)
        if not start <= instant < end:
            continue
        text = message.get("text")
        if not isinstance(text, str) or len(text) > 4096:
            raise bad
        if not text.strip():
            continue
        permalink = f"{workspace}archives/{channel}/p{ts.replace('.', '')}"
        rows.append({"id": f"{team}:{channel}:{ts}", "revision": revision, "text": text, "url": permalink})
        if len(rows) > 64:
            raise bad
    return rows


def _run(argv, env):
    parser = result.ArgParser(prog="utility-slack-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--journal-date", type=date.fromisoformat)
    parser.add_argument("--journal-zone")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="supply --url and --profile") from None
    try:
        if (args.journal_date is None) != (args.journal_zone is None):
            raise ValueError
        window = diary_day.bounds(args.journal_date, args.journal_zone) if args.journal_date else None
    except ValueError:
        raise ConnectorError("provider", reason="journal read requires a date and explicit IANA time zone") from None
    deadline = time.monotonic() + 115  # Leave time for JSON output before Fetch's 120s timeout.
    token, team, channel, root = _authorize(args.url, args.profile, deadline)
    messages = _thread(token, channel, root, deadline, max_pages=5 if window else None)
    if window:
        workspace, _, _ = _parse_link(args.url)
        items = _journal_items(messages, window, workspace, team, channel)
        if any(token in row["text"] for row in items):
            raise ConnectorError("provider", reason="remove the exposed Slack token and rotate it before retrying")
        return items
    profile = f"slack:{args.profile}"
    markdown = connector.normalize_item("\n\n".join(map(_render, messages)) + "\n", args.url, profile)
    if token in markdown:
        raise ConnectorError("provider", reason="remove the exposed Slack token and rotate it before retrying")
    return [{"id": f"{profile}:{team}:{channel}:{root}", "markdown": markdown}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
