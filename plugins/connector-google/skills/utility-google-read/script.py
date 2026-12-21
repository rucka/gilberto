"""Read a complete Google Calendar day without interactive login or shared caches."""

import json
import os
import runpy
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

CORE = Path(os.environ.get("GILBERTO_CORE_SKILLS") or Path(__file__).resolve().parents[3] / "gilberto-core/skills")
sys.path.insert(0, str(CORE))
try:
    from _lib import connector, frontmatter, integrations, plugins, result, secrets, vault_io
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "Set GILBERTO_CORE_SKILLS to the core skills directory."}]}))
    sys.exit(1)

SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
REAUTHORIZE = "Reauthorize this profile with calendar.events.readonly and replace its secret."


def _events(profile):
    try:
        from gcalcli.auth import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        raise ConnectorError("provider", fix="Install gcalcli in the refresh interpreter.") from None

    try:
        info = json.loads(secrets.get("google", profile.split(":")[1]))
        if info["scopes"] != [SCOPE]:
            raise ValueError
        # Refresh from the selected profile, never reuse a cached access token.
        auth = {key: info[key] for key in ("client_id", "client_secret", "refresh_token", "scopes")}
        credentials = Credentials.from_authorized_user_info(auth, scopes=[SCOPE])
    except (ConnectorError, KeyError, TypeError, ValueError, OSError):
        raise ConnectorError("auth", fix=REAUTHORIZE) from None
    refresh = credentials.refresh

    def refresh_read_only(request):
        from google.auth.exceptions import RefreshError

        refresh(request)
        # google-auth only warns about a broader grant; an omitted scope leaves granted_scopes None.
        granted = credentials.granted_scopes
        if granted is not None and set(granted) != {SCOPE}:
            raise RefreshError("granted scope differs")

    credentials.refresh = refresh_read_only
    return build("calendar", "v3", credentials=credentials, cache_discovery=False).events()


def _page(events, params):
    from google.auth.exceptions import RefreshError
    from googleapiclient.errors import HttpError

    try:
        return events.list(**params).execute()
    except RefreshError:
        raise ConnectorError("auth", fix=REAUTHORIZE) from None
    except HttpError as error:
        status = error.resp.status
        if status >= 500 or status == 408:
            raise OSError from None  # Transient failure for connector.retry.
        if status == 429 or (status == 403 and _throttled(error.content)):
            raise ConnectorError("rate-limit", fix="Wait for Calendar quota to reset before refreshing again.") from None
        if status in (401, 403):
            raise ConnectorError("auth", fix=REAUTHORIZE) from None
        if status == 404:
            raise ConnectorError("not-found", fix="Check the calendar ID and sharing settings.") from None
        raise ConnectorError("provider", fix="Check Calendar API access and retry.") from None


def _throttled(content):
    try:
        errors = json.loads(content)["error"]["errors"]
        return any(e["reason"] in ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded") for e in errors)
    except (KeyError, TypeError, ValueError):
        return False


def _occurrence(event, lower, upper):
    zone = lower.tzinfo
    start, end = event["start"], event["end"]
    all_day = "date" in start
    if all_day:
        start, end = date.fromisoformat(start["date"]), date.fromisoformat(end["date"])
        lower, upper = lower.date(), upper.date()
    else:
        start, end = datetime.fromisoformat(start["dateTime"]), datetime.fromisoformat(end["dateTime"])
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError
    if end <= start:
        raise ValueError
    if start >= upper or end <= lower:
        return None
    if not all_day:
        start, end = start.astimezone(zone), end.astimezone(zone)
    title = event.get("summary", "")
    if not isinstance(title, str):
        raise ValueError
    instant = datetime.combine(start, time.min, zone) if all_day else start
    return instant.timestamp(), dict(title=" ".join(title.split()) or "Busy", all_day=all_day,
                                     start=start.isoformat(), end=end.isoformat())


def read_day(profile, calendar, day, zone):
    """Return normalized occurrences only after every page has been validated."""
    lower = datetime.combine(day, time.min, tzinfo=zone)
    upper = lower + timedelta(days=1)
    # The UTC day overlaps this date in every calendar zone. Include it for
    # all-day events, then filter the response against the original local day.
    params = dict(calendarId=calendar, singleEvents=True, timeZone=zone.key,
                  timeMin=min(lower, lower.replace(tzinfo=UTC)).isoformat(),
                  timeMax=max(upper, upper.replace(tzinfo=UTC)).isoformat(),
                  fields="nextPageToken,items(id,status,summary,start,end)")
    tokens = set()
    items = {}
    try:
        events = _events(profile)
        while True:
            page = connector.retry(lambda: _page(events, params))
            if not isinstance(page["items"], list):
                raise ValueError
            for event in page["items"]:
                uid = event["id"]
                if not isinstance(uid, str) or not uid.strip():
                    raise ValueError
                if event.get("status") == "cancelled":
                    continue
                occurrence = _occurrence(event, lower, upper)
                if occurrence is not None:
                    instant, fields = occurrence
                    md = frontmatter.dump(dict(calendar=calendar, **fields), fields["title"])
                    items[uid] = instant, connector.normalize_item(
                        md, calendar, profile, type="calendar-event", created=day.isoformat()
                    )
            if "nextPageToken" not in page:
                return [
                    {"id": uid, "markdown": items[uid][1]}
                    for uid in sorted(items, key=lambda uid: (items[uid][0], uid))
                ]
            token = page["nextPageToken"]
            if not isinstance(token, str) or not token or token in tokens:
                raise ValueError
            tokens.add(token)
            params["pageToken"] = token
    except ConnectorError:
        raise
    except Exception:
        # Transport and SDK exceptions may embed the request or private provider data.
        raise ConnectorError("provider", fix="Check connectivity and retry the complete calendar read.") from None


def _configuration(env, target, explicit):
    try:
        root = vault_io.vault_root(env)
        if not any(row["plugin"] == "connector-google" and row["enabled"] for row in plugins.rows(root)):
            raise ValueError
        slug = integrations.resolve_profile(root, target, "google", explicit=explicit)
        path = vault_io.resolve(root, f"anatomy/integrations/google/{slug}.md")
        config = integrations.validate_integration(path)
        expected = ("google", slug, f"keychain:gilberto/google/{slug}")
        if (config["provider"], config["profile"], config["secret"]) != expected:
            raise ValueError
        match config["channels"]:
            case [str(calendar)] if calendar.strip():
                return root, f"google:{slug}", calendar
            case _:
                raise ValueError
    except (result.MechanicError, KeyError, ValueError, OSError):
        raise ConnectorError("profile-unresolved", reason=(
            "Check GILBERTO_ROOT, enable connector-google and configure one calendar and the matching profile secret."
        )) from None


def _refresh(argv, env):
    parser = result.ArgParser(prog="utility-google-read", allow_abbrev=False)
    parser.add_argument("--refresh", action="store_true", required=True)
    parser.add_argument("--timezone", required=True)
    parser.add_argument("--date")
    parser.add_argument("--profile")
    parser.add_argument("--target")
    try:
        args = parser.parse_args(argv)
        zone = ZoneInfo(args.timezone)
        day = date.fromisoformat(args.date) if args.date is not None else datetime.now(zone).date()
        if day == date.max or (args.date is not None and args.date != day.isoformat()):
            raise ValueError
    except (result.MechanicError, KeyError, ValueError, OSError):
        raise ConnectorError("provider", reason="Use --refresh --timezone AREA/CITY and optionally --date YYYY-MM-DD.") from None

    note = f"journey/{day:%Y/%m}/{day}.md"
    root, profile, calendar = _configuration(env, args.target or note, args.profile)
    try:
        items = read_day(profile, calendar, day, zone)
    except ConnectorError as error:
        raise ConnectorError(error.code, reason=error.extra.get("fix", "Check calendar access and retry.")) from None
    try:
        reconcile = runpy.run_path(str(CORE / "gilberto-capability-journey-agenda/script.py"))["reconcile"]
        changed = reconcile(root, day, calendar, profile, items)
    except Exception:
        raise ConnectorError("provider", reason="Check the Journey day template, agenda markers and vault permissions.") from None
    return ([note], []) if changed else ([], [note])


if __name__ == "__main__":
    sys.exit(result.run(_refresh, sys.argv[1:], os.environ))
