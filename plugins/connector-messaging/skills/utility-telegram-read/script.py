import http.client
import json
import os
import re
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector, integrations, plugins, result, secrets, vault_io
from _lib.connector import ConnectorError


def _authorize(root, profile, chat):
    try:
        path = integrations.integration_path(root, "telegram", profile)
        config = integrations.validate_integration(path) if path else {}
        channels = config.get("channels")
        ref = f"keychain:gilberto/telegram/{profile}"
        if (config.get("provider") != "telegram" or config.get("profile") != profile
                or config.get("secret") != ref or not isinstance(channels, list)
                or chat not in map(str, channels)):
            raise ConnectorError("auth")
        token = secrets.resolve(ref)
        if not isinstance(token, str) or not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ConnectorError("auth")
        return token
    except (result.MechanicError, OSError, ValueError):
        raise ConnectorError("auth") from None


def _get_updates(token):
    with closing(http.client.HTTPSConnection("api.telegram.org", timeout=10)) as conn:
        conn.request("GET", f"/bot{token}/getUpdates?limit=100&timeout=0")
        with conn.getresponse() as response:
            if response.status != 200:
                raise ConnectorError({401: "auth", 429: "rate-limit"}.get(response.status, "provider"))
            data = json.load(response)
    if not isinstance(data, dict) or data.get("ok") is not True or not isinstance(data.get("result"), list):
        raise ConnectorError("provider")
    return data["result"]


def _poll(token):
    try:
        return connector.retry(lambda: _get_updates(token))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        # run_utility logs raw OSErrors, which can include the token-bearing path.
        raise ConnectorError("provider") from None


def _items(updates, chat, profile, token):
    items = []
    for update in updates:
        if not isinstance(update, dict):
            continue
        match update.get("message", update.get("channel_post")):
            case {"chat": {"id": sender}, "message_id": number, "date": date, "text": str(text)}:
                if type(sender) is not int or str(sender) != chat or type(number) is not int or number <= 0:
                    continue
                if type(date) is not int or not text or token in text:
                    continue
            case _:
                continue
        try:
            created = datetime.fromtimestamp(date, UTC).date().isoformat()
            text.encode("utf-8")
        except UnicodeEncodeError:
            raise ConnectorError("provider") from None
        except (OverflowError, OSError, ValueError):
            continue
        source = f"telegram://chat/{chat}/{number}"
        # Never parse the message itself as frontmatter.
        header = connector.normalize_item("", source, profile, created=created)
        items.append({"id": f"{profile}:{chat}:{number}", "markdown": header + text})
    return items


def _run(argv, env):
    parser = result.ArgParser(prog="utility-telegram-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    try:
        args = parser.parse_args(argv)
        root = vault_io.vault_root(env)
        registry = plugins.rows(root)
    except (result.MechanicError, UnicodeError):
        raise ConnectorError("provider") from None
    if any(row["plugin"] == "connector-messaging" and not row["enabled"] for row in registry):
        raise ConnectorError("provider", fix="Enable connector-messaging before reading.")
    match = re.fullmatch(r"telegram://chat/(-?[1-9][0-9]*)", args.url)
    if not match:
        raise ConnectorError("auth")
    token = _authorize(root, args.profile, match[1])
    return _items(_poll(token), match[1], f"telegram:{args.profile}", token)


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
