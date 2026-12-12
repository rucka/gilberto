"""Reconcile a complete calendar snapshot in the root Journey day."""

import hashlib
import json
import os
import re
import runpy
from datetime import date, datetime
from pathlib import Path

from _lib import frontmatter, validate, vault_io
from _lib.atomic_write import Transaction
from _lib.result import MechanicError


def _key(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]


def _row(fields, zone):
    title = " ".join(fields["title"].split()) or "Busy"
    title = re.sub(r"([\\\x60*_[\]{}()<>#+!|~&])", r"\\\1", title)
    if fields["all_day"]:
        start = datetime.combine(date.fromisoformat(fields["start"]), datetime.min.time(), zone)
        label = "All day"
    else:
        start, end = (datetime.fromisoformat(fields[k]) for k in ("start", "end"))
        if start.tzinfo is None or end.tzinfo is None:
            raise MechanicError("INVALID_ARGS")
        label = f"{start.astimezone(zone):%H:%M}–{end.astimezone(zone):%H:%M}"
    return start.timestamp(), f"- {label} {title}"


def _snapshot(profile, calendar, zone, items):
    rows = {}
    try:
        for item in items:
            fields, _ = frontmatter.parse(item["markdown"])
            if (fields["source"], fields["source_profile"], fields["calendar"]) != ("google-calendar", profile, calendar):
                raise MechanicError("INVALID_ARGS", detail="mixed calendar snapshot")
            rows[item["id"]] = _row(fields, zone)
    except (AttributeError, KeyError, TypeError, ValueError):
        raise MechanicError("INVALID_ARGS", detail="invalid calendar snapshot") from None
    return sorted((start, uid, row) for uid, (start, row) in rows.items())


def _section(lines, start, stop, heading, eol):
    """Find a heading within its parent or insert it before the next section."""
    boundary = re.compile(r"^#{1,%d}[ \t]" % heading.index(" "))
    at = stop
    found = None
    i = start
    while i < stop:
        line = lines[i].rstrip()
        fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
        if fence and (fence[1][0] == "~" or "`" not in fence[2]):
            close = re.compile(r" {0,3}" + fence[1] + fence[1][0] + "*")
            end = next((j for j in range(i + 1, stop) if close.fullmatch(lines[j].rstrip())), None)
            if end is None:  # Never append inside an unterminated example.
                at = min(at, i)
                break
            i = end + 1
            continue
        if boundary.match(line):
            if found is not None:
                break
            if line == heading:
                found = i + 1
            elif heading == "### Events":
                at = min(at, i)
        i += 1
    if found is not None:
        return found, i
    if at and not lines[at - 1].endswith("\n"):
        lines[at - 1] += eol
    lines[at:at] = [heading + eol, eol]
    return at + 2, at + 2


_MARKER = re.compile(r"<!--\s*/?gilberto:agenda")
_OPEN = re.compile(r"<!-- gilberto:agenda:([a-f0-9]{32}):([a-f0-9]{32}) -->")


def _merge(text, scope, rows):
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    agenda = _section(lines, 0, len(lines), "## Agenda", eol)
    start, stop = _section(lines, *agenda, "### Events", eol)
    seen = set()
    owned = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not _MARKER.search(line):
            i += 1
            continue
        marker = _OPEN.fullmatch(line.rstrip("\r\n"))
        if not marker or marker.groups() in seen or not start <= i < stop - 2:
            raise MechanicError("INVALID_INDEX")
        if not lines[i + 1].startswith("- ") or _MARKER.search(lines[i + 1]):
            raise MechanicError("INVALID_INDEX")
        if lines[i + 2].rstrip("\r\n") != marker[0].replace("<!-- ", "<!-- /"):
            raise MechanicError("INVALID_INDEX")
        seen.add(marker.groups())
        if marker[1] == scope:
            owned.append(i)
        i += 3
    block = []
    for _, uid, row in rows:
        tag = f"gilberto:agenda:{scope}:{_key(uid)}"
        block.extend([f"<!-- {tag} -->{eol}", row + eol, f"<!-- /{tag} -->{eol}"])
    previous = [line for i in owned for line in lines[i:i + 3]]
    if previous:
        previous[-1] = previous[-1].rstrip("\r\n") + eol
    if owned and block == previous:
        return text
    at = owned[0] if owned else stop
    for i in reversed(owned):
        del lines[i:i + 3]
    if block and at and not lines[at - 1].endswith("\n"):
        block.insert(0, eol)
    lines[at:at] = block
    return "".join(lines)


def reconcile(root, profile, calendar, day, zone, items):
    """Return whether the complete snapshot changed the daily note."""
    rows = _snapshot(profile, calendar, zone, items)
    validate.pillar(root, "journey")
    rel = f"journey/{day:%Y/%m}/{day}.md"
    path = vault_io.resolve(root, rel)
    try:
        if os.path.isfile(path):
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
        else:
            script = Path(__file__).resolve().parents[1] / "mechanic-vault-new/script.py"
            render = runpy.run_path(str(script))["render"]
            text = frontmatter.dump(*render(root, "journey", "day", {}, date.today().isoformat()))
        merged = _merge(text, _key(profile, calendar, day.isoformat()), rows)
        if merged == text and os.path.isfile(path):
            return False
        with Transaction() as transaction:
            transaction.mkdir(os.path.dirname(path))
            transaction.write(path, merged)
        return True
    except UnicodeError:
        raise MechanicError("INVALID_ENCODING", path=rel) from None
    except OSError:
        raise MechanicError("WRITE_FAILED", path=rel, rolledBack=True) from None
