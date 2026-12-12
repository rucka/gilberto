"""Expand CalDAV resources into one local day's agenda."""

from datetime import UTC, datetime, time, timedelta
from hashlib import sha256

import recurring_ical_events
from icalendar import Calendar, vDuration
from icalendar.cal import ComponentFactory
from icalendar.parser.ical import CalendarIcalParser

from _lib.connector import ConnectorError
from _lib.frontmatter import dump


def _duration(total, value):
    # timedelta alone loses the distinction between PT24H and P1D.
    clock = value.partition("T")[2]
    elapsed = vDuration.from_ical("PT" + clock) if clock else timedelta()
    return total - elapsed, elapsed


class _CalendarParser(CalendarIcalParser):
    def handle_property(self, name, params, vals, line):
        super().handle_property(name, params, vals, line)
        event = self.component
        if event is None or event.name != "VEVENT":
            return
        if name == "DURATION":
            event.duration_parts = _duration(event[name].dt, vals)
        elif name == "RDATE" and "/" in vals:
            dates = event[name]
            latest = dates[-1] if isinstance(dates, list) else dates
            if not hasattr(event, "periods"):
                event.periods = {}
            for entry, value in zip(latest.dts, vals.split(","), strict=True):
                if isinstance(entry.dt, tuple):
                    start, end = entry.dt
                    if isinstance(end, timedelta):
                        end = _duration(end, value.partition("/")[2])
                    event.periods[start] = end


def _local(value, zone):
    if not isinstance(value, datetime):
        return value
    return value.astimezone(zone) if value.tzinfo else value.replace(tzinfo=zone)


def _master_duration(event, zone):
    if "DURATION" in event:
        return event.duration_parts
    start = _local(event.start, zone).astimezone(UTC)
    end = _local(event.end, zone).astimezone(UTC)
    return timedelta(), end - start


def _end(start, end_or_duration, zone):
    if isinstance(end_or_duration, datetime):
        return _local(end_or_duration, zone)
    days, elapsed = end_or_duration
    start = _local(start, start.tzinfo or zone)
    return ((start + days).astimezone(UTC) + elapsed).astimezone(zone)


def _expand(resource, midnight):
    cal, = _CalendarParser(resource, ComponentFactory(), Calendar.types_factory).parse()
    if cal.errors or not cal.events:
        raise ValueError("Invalid calendar resource")
    series = set()
    zone = midnight.tzinfo
    day = timedelta(days=1)
    earlier = set()
    for event in cal.events:
        # Validate before expansion, which can silently reverse negative ranges.
        if event.errors or not event.get("UID") or event.end < event.start:
            raise ValueError("Invalid event")
        for field in ("DTSTART", "DTEND", "RECURRENCE-ID"):
            if field in event and "TZID" in event[field].params and not event[field].dt.tzinfo:
                raise ValueError("Unknown time zone")
        if isinstance(event.start, datetime):
            # Expansion copies extension fields but drops RDATE and DURATION.
            periods = getattr(event, "periods", {})
            event["X-GILBERTO-DURATION"] = _master_duration(event, zone), periods
            for start, end_or_duration in periods.items():
                local = _local(start, zone)
                if local < midnight - day and _end(start, end_or_duration, zone) > midnight:
                    earlier.add(local)
        if any(key in event for key in ("RRULE", "RDATE", "RECURRENCE-ID")):
            series.add(event["UID"])

    # An elapsed duration can extend past the library's wall-clock end.
    query = recurring_ical_events.of(cal)
    events = query.between(midnight - day, midnight + day)
    # The library only looks back by the master duration for longer periods.
    for start in earlier:
        events.extend(item for item in query.at(start) if _local(item.start, zone) == start)
    for event in events:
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
                all_day = not isinstance(start, datetime)
                if all_day:
                    end = event.end
                    if not start <= day < end:
                        continue
                else:
                    master, periods = event["X-GILBERTO-DURATION"]
                    end = _end(event.start, periods.get(event.start, master), zone)
                    if start >= tomorrow or (start < midnight and end <= midnight):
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
