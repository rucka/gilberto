"""Reconcile a complete, chronologically ordered calendar snapshot in the root Journey."""

import hashlib
import html
import importlib.util
import os
import re
import sys
from datetime import datetime

SKILLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SKILLS)

from _lib import frontmatter, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction  # noqa: E402
from _lib.connector import ConnectorError  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

BLOCK = re.compile(
    r"^<!-- gilberto:agenda ([0-9a-f]{64}(?: [0-9a-f]{64})?) -->\r?\n"
    r"((?:- [^\r\n]*\r?\n)+)"
    r"<!-- /gilberto:agenda \1 ([0-9a-f]{64}) -->(?:\r?\n|$)", re.M
)


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _day_template(root, day):
    path = os.path.join(SKILLS, "mechanic-vault-new", "script.py")
    spec = importlib.util.spec_from_file_location("mechanic_vault_new", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return frontmatter.dump(*module.render(root, "journey", "day", {}, day.isoformat()))


def _row(item, day, calendar, profile):
    fm, title = frontmatter.parse(item["markdown"])
    if (fm["type"], fm["created"], fm["source"], fm["source_profile"]) != (
        "calendar-event", day.isoformat(), calendar, profile
    ):
        raise ValueError
    if re.search(r"<!--\s*/?gilberto:agenda", title):
        raise ValueError
    title = " ".join(title.split())
    title = re.sub(r"([\\`*_\[\]~|])", r"\\\1", html.escape(title, quote=False))
    when = "All day" if fm["all_day"] else "–".join(
        datetime.fromisoformat(fm[key]).strftime("%H:%M") for key in ("start", "end")
    )
    return f"- {when} {title or 'Busy'}"


def _visible(text):
    """Mask fenced lines without moving offsets into the original note."""
    lines = text.split("\n")
    fence = None
    for i, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
        if fence is None:
            if not marker or (marker[1].startswith("`") and "`" in marker[2]):
                continue
            fence = marker[1]
            opening = i
        elif marker and marker[1].startswith(fence) and not marker[2].strip(" \t\r"):
            fence = None
        lines[i] = " " * len(line)
    if fence:
        # Keep an unfinished example outside any newly inserted sections.
        if not any(line.strip() for line in lines[:opening]):
            raise ValueError("Unclosed code fence")
        return "\n".join(lines[:opening]) + "\n"
    return "\n".join(lines)


def _section(text, visible, heading, level, eol):
    """Split at a unique heading and the next heading of equal or higher rank."""
    matches = list(re.finditer(rf"^{heading}[ \t]*(?:\r?\n|$)", visible, re.M))
    if not matches:
        child = re.search(r"^###\s", visible, re.M) if level == 3 else None
        at = child.start() if child else len(text)
        sep = "" if not at or text[at - 1] == "\n" else eol
        return text[:at] + sep + heading + eol, "", "", text[at:]
    (match,) = matches
    head, body = text[:match.end()], text[match.end():]
    visible = visible[match.end():]
    stop = re.search(rf"^#{{1,{level}}}[ \t]", visible, re.M)
    end = stop.start() if stop else len(body)
    return head if head.endswith("\n") else head + eol, body[:end], visible[:end], body[end:]


def _block(key, row, eol):
    contents = row + "\n"
    return (f"<!-- gilberto:agenda {key} -->\n{contents}"
            f"<!-- /gilberto:agenda {key} {_digest(contents)} -->\n").replace("\n", eol)


def _replace(events, owned, blocks):
    """Reuse managed positions without moving or terminating manual lines."""
    if not owned:
        snapshot = "".join(blocks)
        return events + snapshot if events.endswith("\n") else snapshot + events

    parts = []
    pos = 0
    for i, match in enumerate(owned):
        parts.append(events[pos:match.start()])
        stop = None if i == len(owned) - 1 else i + 1
        replacement = "".join(blocks[i:stop])
        if not match[0].endswith("\n"):
            replacement = replacement.rstrip("\r\n")
        parts.append(replacement)
        pos = match.end()
    parts.append(events[pos:])
    return "".join(parts)


def _merge(text, key, rows, eol):
    visible = _visible(text)
    text, tail = text[:len(visible)], text[len(visible):]
    before, agenda, agenda_view, after = _section(text, visible, "## Agenda", 2, eol)
    intro, events, events_view, rest = _section(agenda, agenda_view, "### Events", 3, eol)
    seen = set()
    owned = []
    for match in BLOCK.finditer(events_view):
        tag, contents, checksum = match.groups()
        # A manual edit inside a managed block must never be silently discarded.
        if tag in seen or checksum != _digest(contents.replace("\r\n", "\n")):
            raise ValueError
        seen.add(tag)
        if tag.split()[0] == key:
            owned.append(match)
    if len(re.findall(r"<!--[ \t]*/?gilberto:agenda", visible)) != 2 * len(seen):
        raise ValueError

    # Older snapshots use one checksummed block for the whole calendar.
    if key in seen:
        if len(owned) != 1:
            raise ValueError
        if owned[0][2].splitlines() == list(rows.values()):
            return text + tail

    blocks = [_block(f"{key} {uid}", row, eol) for uid, row in rows.items()]
    return before + intro + _replace(events, owned, blocks) + rest + after + tail


def reconcile(root, day, calendar, source_profile, items):
    """Return whether the day note changed. Fail closed on unsafe input or edits."""
    try:
        root = os.path.realpath(root)
        validate.pillar(root, "journey")
        path = vault_io.resolve(root, f"journey/{day:%Y/%m}/{day}.md")
        key = _digest(f"{source_profile}\0{calendar}\0{day}")
        rows = {_digest(item["id"]): _row(item, day, calendar, source_profile) for item in items}
        exists = os.path.isfile(path)
        if exists:
            with open(path, encoding="utf-8", newline="") as note:
                text = note.read()
        else:
            text = _day_template(root, day)
        merged = _merge(text, key, rows, "\r\n" if "\r\n" in text else "\n")
        if exists and merged == text:
            return False
        with Transaction() as txn:
            txn.mkdir(os.path.dirname(path))
            txn.write(path, merged)
        return True
    except (OSError, ValueError, KeyError, TypeError, MechanicError):
        raise ConnectorError("provider", fix="Check the Journey day template, note markers and write access.") from None
