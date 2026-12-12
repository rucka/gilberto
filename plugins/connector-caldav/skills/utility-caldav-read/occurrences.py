"""Expand CalDAV resources into one local day's agenda."""

from datetime import UTC, datetime, time, timedelta
from hashlib import sha256

import recurring_ical_events
from icalendar import Calendar, vDuration
from icalendar.cal import ComponentFactory
from icalendar.parser.ical import CalendarIcalParser

from _lib.connector import ConnectorError
from _lib.frontmatter import dump


class _CalendarParser(CalendarIcalParser):
    def handle_property(self, name, params, vals, line):
        super().handle_property(name, params, vals, line)
        if name == "DURATION" and self.component.name == "VEVENT":
            # timedelta alone loses the distinction between PT24H and P1D.
            clock = vals.partition("T")[2]
            self.component.elapsed = vDuration.from_ical("PT" + clock) if clock else timedelta()


def _local(value, zone):
    if not isinstance(value, datetime):
        return value
    return value.astimezone(zone) if value.tzinfo else value.replace(tzinfo=zone)


def _duration(event, zone):
    wall = event.end - event.start
    if "DURATION" in event:
        return wall, wall - event.elapsed, event.elapsed
    start = _local(event.start, zone).astimezone(UTC)
    end = _local(event.end, zone).astimezone(UTC)
    return wall, timedelta(), end - start


def _end(event, zone):
    if not isinstance(event.start, datetime):
        return event.end
    wall, days, elapsed = event["X-GILBERTO-DURATION"]
    if event.end - event.start != wall:  # RDATE with its own period
        return _local(event.end, zone)
    start = _local(event.start, event.start.tzinfo or zone)
    return ((start + days).astimezone(UTC) + elapsed).astimezone(zone)


def _expand(resource, midnight):
    cal, = _CalendarParser(resource, ComponentFactory(), Calendar.types_factory).parse()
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
        if isinstance(event.start, datetime):
            # Expansion copies extension fields but replaces DURATION with DTEND.
            event["X-GILBERTO-DURATION"] = _duration(event, midnight.tzinfo)
        if any(key in event for key in ("RRULE", "RDATE", "RECURRENCE-ID")):
            series.add(event["UID"])

    # An elapsed duration can extend past the library's wall-clock end.
    day = timedelta(days=1)
    for event in recurring_ical_events.of(cal).between(midnight - day, midnight + day):
        if event.get("STATUS", "").upper() == "CANCELLED":
            continue
        # Expansion synthesizes RECURRENCE-ID even for movable single events.
        uid = event["UID"]
        original = event["RECURRENCE-ID"].dt.isoformat() if uid in series else ""
        key = sha256(f"{uid}\0{original}".encode()).hexdigest()
        yield key, event


def normalize(resources, day, zone, calendar, source_profile):
    midnight = datetime.combine(day, time.min, zone)
    tomorrow = midnight + timedelta(days=1)
    items = {}
    try:
        for resource in resources:
            for key, event in _expand(resource, midnight):
                start = _local(event.start, zone)
                end = _end(event, zone)
                all_day = not isinstance(start, datetime)
                if all_day:
                    if not start <= day < end:
                        continue
                elif start >= tomorrow or (start < midnight and end <= midnight):
                    continue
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
