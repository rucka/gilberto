"""One explicit local calendar day, expressed as a half-open UTC window."""
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def zone(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", name)
            or name in ("localtime", "posixrules", "Factory") or name.startswith(("posix/", "right/"))):
        raise ValueError("use an explicit IANA time zone")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise ValueError("unknown IANA time zone") from None


def bounds(day, name):
    tz = zone(name)
    try:
        # Construct both local midnights separately: a day can be 23 or 25 hours.
        start = datetime.combine(day, time.min, tz).astimezone(timezone.utc)
        end = datetime.combine(day + timedelta(days=1), time.min, tz).astimezone(timezone.utc)
    except OverflowError:
        raise ValueError("journal date is out of range") from None
    if start >= end:
        raise ValueError("journal date has no local-day window")
    return start, end


def metadata(day, name):
    start, end = bounds(day, name)
    return {"date": day.isoformat(), "zone": name, "start_utc": start.isoformat(), "end_utc": end.isoformat()}
