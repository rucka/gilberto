"""Expand CalDAV resources into one local day's agenda."""

from datetime import datetime, time, timedelta
from hashlib import sha256

import recurring_ical_events
from icalendar import Calendar

from _lib.connector import ConnectorError
from _lib.frontmatter import dump


def _local(value, zone):
    if not isinstance(value, datetime):
        return value
    return value.astimezone(zone) if value.tzinfo else value.replace(tzinfo=zone)


def _expand(resource, midnight):
    cal = Calendar.from_ical(resource)
    if cal.errors or not cal.events:
        raise ValueError("Invalid calendar resource")
    series = set()
    for event in cal.events:
        # Validate before expansion, which can silently reverse negative ranges.
        if event.errors or not event.get("UID") or event.end < event.start:
            raise ValueError("Invalid event")
        for field in ("DTSTART", "DTEND", "RECURRENCE-ID"):
            if field in event and "TZID" in event[field].params and not event[field].dt.tzinfo:
                raise ValueError("Unknown time zone")
        if any(key in event for key in ("RRULE", "RDATE", "RECURRENCE-ID")):
            series.add(event["UID"])

    for event in recurring_ical_events.of(cal).between(midnight, midnight + timedelta(days=1)):
        if event.get("STATUS", "").upper() == "CANCELLED":
            continue
        # Expansion synthesizes RECURRENCE-ID even for movable single events.
        uid = event["UID"]
        original = event["RECURRENCE-ID"].dt.isoformat() if uid in series else ""
        key = sha256(f"{uid}\0{original}".encode()).hexdigest()
        yield key, event


def normalize(resources, day, zone, calendar, source_profile):
    midnight = datetime.combine(day, time.min, zone)
    items = {}
    try:
        for resource in resources:
            for key, event in _expand(resource, midnight):
                start = _local(event.start, zone)
                end = _local(event.end, zone)
                all_day = not isinstance(start, datetime)
                instant = datetime.combine(start, time.min, zone) if all_day else start
                hidden = event.get("CLASS", "").upper() in ("PRIVATE", "CONFIDENTIAL")
                title = "Busy" if hidden else " ".join(str(event.get("SUMMARY", "")).split()) or "Busy"
                markdown = dump({
                    "type": "calendar-event",
                    "created": day.isoformat(),
                    "source": calendar,
                    "source_profile": source_profile,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "all_day": all_day,
                }, title)
                items[key] = (instant.timestamp(), markdown)
    except Exception:
        raise ConnectorError("provider", fix="Check calendar data and time zones, then retry.") from None
    return [
        {"id": key, "markdown": items[key][1]}
        for key in sorted(items, key=lambda key: (items[key][0], key))
    ]
