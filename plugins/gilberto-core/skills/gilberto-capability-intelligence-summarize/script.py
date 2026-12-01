#!/usr/bin/env python3
"""gilberto-capability-intelligence-summarize: read-only select of intelligence entities created/updated in a date window (the agent writes the narrative in SKILL.md)."""
import datetime
import json
import os
import re
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import frontmatter, intelligence, result, validate, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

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
    p = result.ArgParser(prog="gilberto-capability-intelligence-summarize", allow_abbrev=False)
    today = datetime.date.today().isoformat()
    p.add_argument("--since", type=_arg, default=today)
    p.add_argument("--until", type=_arg, default=today)
    a = p.parse_args(argv)
    if a.since > a.until:
        raise MechanicError("INVALID_ARGS", detail="since is after until")
    return a.since, a.until


def _title(fm, body, slug):
    t = fm.get("title")
    if isinstance(t, str) and t.strip():
        return t.strip()
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip() or slug
    return slug


def _entry(root, rel, t, s, e, since, until):
    """-> entry dict, or None when out of window; raises MechanicError(INVALID_ENCODING|INVALID_DATES)."""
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
    return {"entity": str(e), "source": s, "link": f"{intelligence.PILLAR}/{t}/{s}/{intelligence.target(e)}",
            "title": _title(fm, body, str(e)), "type": fm.get("type"),
            "tags": [x for x in tags if isinstance(x, str)] if isinstance(tags, list) else [],
            "created": created, "updated": updated}


def _run(argv, env):
    since, until = _window(argv)
    root = vault_io.vault_root(env)
    validate.pillar(root, intelligence.PILLAR)
    pillar = vault_io.resolve(root, intelligence.PILLAR)
    skipped = []
    try:
        folders = [t for t in intelligence.dirs(pillar) if not t.startswith("_")]
    except OSError:
        folders = []
        skipped.append({"path": intelligence.PILLAR, "reason": "UNREADABLE"})
    if os.path.isdir(os.path.join(pillar, intelligence.UNCATEGORIZED)):
        folders.append(intelligence.UNCATEGORIZED)
    topics = []
    for t in folders:
        sources = []
        tdir = os.path.join(pillar, t)
        try:
            slugs = intelligence.dirs(tdir)
        except OSError:
            skipped.append({"path": f"{intelligence.PILLAR}/{t}", "reason": "UNREADABLE"})
            continue
        for s in slugs:
            try:
                ents = intelligence.entities(os.path.join(tdir, s), s)
            except OSError:
                skipped.append({"path": f"{intelligence.PILLAR}/{t}/{s}", "reason": "UNREADABLE"})
                continue
            found = []
            for e in ents:
                rel = f"{intelligence.PILLAR}/{t}/{s}/{intelligence.target(e)}.md"
                try:
                    entry = _entry(root, rel, t, s, e, since, until)
                except MechanicError as err:
                    skipped.append({"path": rel, "reason": err.code})
                    continue
                if entry:
                    found.append(entry)
            if found:
                found.sort(key=lambda x: x["entity"])
                found.sort(key=lambda x: x["updated"] or "", reverse=True)
                sources.append({"source": s, "entities": found})
        if sources:
            topics.append({"topic": "Uncategorized" if t == intelligence.UNCATEGORIZED else t, "sources": sources})
    topics.sort(key=lambda x: x["topic"])
    return {"status": "ok", "window": {"since": since, "until": until}, "topics": topics, "skipped": skipped, "errors": []}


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
        out, code = {"status": "error", "window": None, "topics": [], "skipped": [], "errors": [e.as_dict()]}, 1
    print(json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
