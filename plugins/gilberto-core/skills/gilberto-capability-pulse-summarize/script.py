#!/usr/bin/env python3
"""gilberto-capability-pulse-summarize: read-only select of pulse entities created/updated in a date window, medical/sensitive ones redacted (the agent writes the narrative in SKILL.md)."""
import datetime
import json
import os
import re
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import frontmatter, intelligence, result, validate, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "pulse"
UNCATEGORIZED = "_uncategorized"
MEDICAL = "medical"
SENSITIVE = "sensitive"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _date(v):
    """-> ISO date string, or None when not a valid `YYYY-MM-DD` date."""
    if not isinstance(v, str) or not DATE.fullmatch(v):
        return None
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        return None
    return v


def _arg(v):
    if _date(v) is None:
        raise MechanicError("INVALID_ARGS", detail=f"{v!r} is not an ISO date YYYY-MM-DD")
    return v


def _window(argv):
    p = result.ArgParser(prog="gilberto-capability-pulse-summarize", allow_abbrev=False)
    today = datetime.date.today().isoformat()
    p.add_argument("--since", type=_arg, default=today)
    p.add_argument("--until", type=_arg, default=today)
    a = p.parse_args(argv)
    if a.since > a.until:
        raise MechanicError("INVALID_ARGS", detail="since is after until")
    return a.since, a.until


def _title(fm, body, slug, redacted):
    t = fm.get("title")
    if isinstance(t, str) and t.strip():
        return t.strip()
    if not redacted:
        for line in body.splitlines():
            if line.startswith("# "):
                return line[2:].strip() or slug
    return slug


_RAW_FM = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.S)
_TAG_KEY = re.compile(r"(?i)(tags?)\s*:(.*)")
_TOKEN = re.compile(r"[^\s,\[\]\"']+")


def _sensitive(text):
    """Fail-closed: True when any tag/tags value (flow, block, scalar, any case/quoting) is 'sensitive' or uninterpretable."""
    m = _RAW_FM.match(text)
    if not m:
        return False
    chunks, cur = [], None
    for line in m.group(1).splitlines():
        km = _TAG_KEY.match(line)
        if km:
            cur = [km.group(2)]
            chunks.append(cur)
        elif cur is not None and (not line.strip() or line[0] in " \t-"):
            cur.append(line)
        else:
            cur = None
    for chunk in chunks:
        raw = "\n".join(re.sub(r"(^|\s)#.*$", "", ln) for ln in chunk)
        if "{" in raw or raw.count("[") > 1 or "- [" in raw:
            return True
        for tok in _TOKEN.findall(raw):
            t = tok.lstrip("-#").lower()
            if t == SENSITIVE or t.isdigit():
                return True
    return False


def _entry(root, rel, sub, e, since, until):
    """-> entry dict, or None when out of window; raises MechanicError(INVALID_ENCODING|INVALID_DATES|UNREADABLE)."""
    try:
        with open(vault_io.resolve(root, rel), encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", path=rel)
    except OSError:
        raise MechanicError("UNREADABLE", path=rel)
    fm, body = frontmatter.parse(text)
    created, updated = _date(fm.get("created")), _date(fm.get("updated"))
    if created is None and updated is None:
        raise MechanicError("INVALID_DATES", path=rel)
    if not any(d and since <= d <= until for d in (created, updated)):
        return None
    tags = fm.get("tags")
    tags = [x for x in tags if isinstance(x, str)] if isinstance(tags, list) else []
    redacted = sub == MEDICAL or _sensitive(text)
    return {"entity": str(e), "link": f"{PILLAR}/{sub}/{intelligence.target(e)}",
            "title": _title(fm, body, str(e), redacted), "type": fm.get("type"),
            "tags": [] if redacted else tags, "created": created, "updated": updated, "redacted": redacted}


def _run(argv, env):
    since, until = _window(argv)
    root = vault_io.vault_root(env)
    validate.pillar(root, PILLAR)
    pillar = vault_io.resolve(root, PILLAR)
    skipped = []
    try:
        folders = list(intelligence.dirs(pillar))
    except OSError:
        folders = []
        skipped.append({"path": PILLAR, "reason": "UNREADABLE"})
    if os.path.isdir(os.path.join(pillar, UNCATEGORIZED)):
        folders.append(UNCATEGORIZED)
    subs = []
    for sub in folders:
        try:
            ents = intelligence.entities(os.path.join(pillar, sub), sub)
        except OSError:
            skipped.append({"path": f"{PILLAR}/{sub}", "reason": "UNREADABLE"})
            continue
        found = []
        for e in ents:
            rel = f"{PILLAR}/{sub}/{intelligence.target(e)}.md"
            try:
                entry = _entry(root, rel, sub, e, since, until)
            except MechanicError as err:
                skipped.append({"path": rel, "reason": err.code})
                continue
            if entry:
                found.append(entry)
        if found:
            found.sort(key=lambda x: x["entity"])
            found.sort(key=lambda x: x["updated"] or "", reverse=True)
            subs.append({"sub": "Uncategorized" if sub == UNCATEGORIZED else sub, "entities": found})
    subs.sort(key=lambda x: x["sub"])
    return {"status": "ok", "window": {"since": since, "until": until}, "subs": subs, "skipped": skipped, "errors": []}


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env

    def _term(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _term)
    try:
        out, code = _run(argv, env), 0
    except MechanicError as e:
        result.log(f"error: {e.code}")
        out, code = {"status": "error", "window": None, "subs": [], "skipped": [], "errors": [e.as_dict()]}, 1
    print(json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
