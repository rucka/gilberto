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
    r"^<!-- gilberto:agenda ([0-9a-f]{64}) -->\r?\n"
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
    if "<!--" in title or "\n" in title or "\r" in title:
        raise ValueError
    title = re.sub(r"([\\`*_\[\]~|])", r"\\\1", html.escape(title.strip(), quote=False))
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
        elif marker and marker[1].startswith(fence) and not marker[2].strip(" \t\r"):
            fence = None
        lines[i] = " " * len(line)
    if fence:
        raise ValueError("Unclosed code fence")
    return "\n".join(lines)


def _section(text, visible, heading, level, eol):
    """Split at a unique heading and the next heading of equal or higher rank."""
    matches = list(re.finditer(rf"^{heading}[ \t]*(?:\r?\n|$)", visible, re.M))
    if not matches:
        sep = "" if not text or text.endswith("\n") else eol
        return text + sep + heading + eol, "", "", ""
    (match,) = matches
    head, body = text[:match.end()], text[match.end():]
    visible = visible[match.end():]
    stop = re.search(rf"^#{{1,{level}}}[ \t]", visible, re.M)
    end = stop.start() if stop else len(body)
    return head if head.endswith("\n") else head + eol, body[:end], visible[:end], body[end:]


def _merge(text, key, rows, eol):
    visible = _visible(text)
    before, agenda, agenda_view, after = _section(text, visible, "## Agenda", 2, eol)
    intro, events, events_view, rest = _section(agenda, agenda_view, "### Events", 3, eol)
    blocks = {}
    for match in BLOCK.finditer(events_view):
        source, contents, checksum = match.groups()
        # A manual edit inside a managed block must never be silently discarded.
        if source in blocks or checksum != _digest(contents.replace("\r\n", "\n")):
            raise ValueError
        blocks[source] = match.span()
    if len(re.findall(r"<!--[ \t]*/?gilberto:agenda", visible)) != 2 * len(blocks):
        raise ValueError

    start, end = blocks.get(key, (0, 0))
    block = ""
    if rows:
        contents = "\n".join(rows) + "\n"
        block = (f"<!-- gilberto:agenda {key} -->\n{contents}"
                 f"<!-- /gilberto:agenda {key} {_digest(contents)} -->\n").replace("\n", eol)
    return before + intro + events[:start] + block + events[end:] + rest + after


def reconcile(root, day, calendar, source_profile, items):
    """Return whether the day note changed. Fail closed on unsafe input or edits."""
    try:
        root = os.path.realpath(root)
        validate.pillar(root, "journey")
        path = vault_io.resolve(root, f"journey/{day:%Y/%m}/{day}.md")
        key = _digest(f"{source_profile}\0{calendar}\0{day}")
        rows = [_row(item, day, calendar, source_profile) for item in items]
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
