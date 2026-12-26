import hashlib
import re

from . import frontmatter
from .result import MechanicError

START, END = "<!-- gilberto:index -->", "<!-- /gilberto:index -->"


def merge(rel, text, new, today, created, start=START, end=END, code="INVALID_INDEX"):
    """-> new note text, or None when the block is unchanged. Bytes outside the block keep their terminators."""
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
        if text.count(start) or text.count(end):
            raise MechanicError(code, path=rel)
        if text.endswith("\n"):
            eol = "\r\n" if text.endswith("\r\n") else "\n"
        else:
            eol = "\r\n" if "\r\n" in text else "\n"
        sep = "" if not text or re.search(r"\n\r?\n\Z", text) else (eol if text.endswith("\n") else eol * 2)
        merged = f"{text}{sep}{new.replace(chr(10), eol)}{eol}"
    else:
        a, b = text.index(start), text.index(end) + len(end)
        if hashlib.sha256(text[a:b].replace("\r\n", "\n").encode()).digest() == hashlib.sha256(new.encode()).digest():
            return None
        eol = "\r\n" if text.startswith("\r\n", a + len(start)) else "\n"
        merged = text[:a] + new.replace("\n", eol) + text[b:]
    if not created and merged.startswith(("---\n", "---\r\n")):
        merged = frontmatter.set_key(merged, "updated", today)
    return merged
